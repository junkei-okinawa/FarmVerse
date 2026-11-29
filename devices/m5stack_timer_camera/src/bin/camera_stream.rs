//! ピント調整用: Wi-Fi に接続し、ブラウザで MJPEG ストリームを見ながら解像度と画質を変える。
//!
//! - ポート 80: 操作画面 (`/`), 設定変更 (`/control?var=framesize|quality&val=N`),
//!   状態 (`/status`), 静止画 (`/capture`)
//! - ポート 81: MJPEG ストリーム (`/stream`)
//!
//! esp_http_server は 1 サーバー 1 タスクで動くため、ストリーム配信中も操作できるよう
//! サーバーを 2 つに分ける (Arduino の CameraWebServer と同じ構成)。
//!
//! Wi-Fi の SSID / パスワードは cfg.toml (gitignore 対象) に書く。cfg.toml.template 参照。

use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::Arc;

use anyhow::anyhow;
use esp_camera_rs::Camera;
use esp_idf_svc::{
    eventloop::EspSystemEventLoop,
    hal::{delay::FreeRtos, peripherals::Peripherals},
    http::{
        server::{Configuration as HttpConfig, EspHttpServer},
        Method,
    },
    io::Write,
    nvs::EspDefaultNvsPartition,
    wifi::{AuthMethod, BlockingWifi, ClientConfiguration, Configuration as WifiConfig, EspWifi},
};
use esp_idf_sys::camera::*;
use log::{error, info, warn};
use m5stack_timer_camera::{heartbeat, init};

#[toml_cfg::toml_config]
pub struct Config {
    #[default("")]
    wifi_ssid: &'static str,
    #[default("")]
    wifi_password: &'static str,
}

/// 選択できる解像度 (OV3660 の最大は QXGA 2048x1536)
const FRAME_SIZES: &[(&str, framesize_t)] = &[
    ("QVGA 320x240", framesize_t_FRAMESIZE_QVGA),
    ("VGA 640x480", framesize_t_FRAMESIZE_VGA),
    ("SVGA 800x600", framesize_t_FRAMESIZE_SVGA),
    ("XGA 1024x768", framesize_t_FRAMESIZE_XGA),
    ("HD 1280x720", framesize_t_FRAMESIZE_HD),
    ("SXGA 1280x1024", framesize_t_FRAMESIZE_SXGA),
    ("UXGA 1600x1200", framesize_t_FRAMESIZE_UXGA),
    ("QXGA 2048x1536", framesize_t_FRAMESIZE_QXGA),
];
/// フレームバッファは最大解像度で確保する (後から大きい解像度に切り替えられるように)
const MAX_FRAME_SIZE: framesize_t = framesize_t_FRAMESIZE_QXGA;
const INITIAL_FRAME_SIZE: framesize_t = framesize_t_FRAMESIZE_SVGA;
/// フレームバッファ数。2 にするとストリーム中に撮影と送信が並行できる
const FB_COUNT: usize = 2;
/// esp32-camera の JPEG 画質は 0-63 (小さいほど高画質)。小さすぎるとバッファ溢れしやすいので 4 以上に制限
const QUALITY_RANGE: std::ops::RangeInclusive<i32> = 4..=63;

static FRAMES: AtomicU32 = AtomicU32::new(0);
static LAST_BYTES: AtomicU32 = AtomicU32::new(0);
static LAST_WIDTH: AtomicU32 = AtomicU32::new(0);
static LAST_HEIGHT: AtomicU32 = AtomicU32::new(0);

fn main() -> anyhow::Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();

    let peripherals = Peripherals::take()?;
    let board = init(peripherals.pins, MAX_FRAME_SIZE, FB_COUNT)?;
    let mut led = board.led;
    let _bat_hold = board.bat_hold; // drop すると電源保持が外れる
    let camera = Arc::new(board.camera);
    camera.sensor().set_framesize(INITIAL_FRAME_SIZE)?;

    let sysloop = EspSystemEventLoop::take()?;
    let nvs = EspDefaultNvsPartition::take()?;
    let mut wifi = BlockingWifi::wrap(
        EspWifi::new(peripherals.modem, sysloop.clone(), Some(nvs))?,
        sysloop,
    )?;
    let ip = match connect_wifi(&mut wifi) {
        Ok(ip) => ip,
        Err(e) => {
            error!("Wi-Fi 接続失敗: {:?}", e);
            heartbeat(&mut led);
        }
    };

    let _control_server = start_control_server(camera.clone())?;
    let _stream_server = start_stream_server(camera)?;

    info!("==============================================");
    info!("ブラウザで開く: http://{}/", ip);
    info!("==============================================");
    heartbeat(&mut led);
}

fn connect_wifi(wifi: &mut BlockingWifi<EspWifi<'static>>) -> anyhow::Result<String> {
    if CONFIG.wifi_ssid.is_empty() {
        return Err(anyhow!("cfg.toml の wifi_ssid が空です"));
    }
    wifi.set_configuration(&WifiConfig::Client(ClientConfiguration {
        ssid: CONFIG
            .wifi_ssid
            .try_into()
            .map_err(|_| anyhow!("SSID が長すぎます"))?,
        password: CONFIG
            .wifi_password
            .try_into()
            .map_err(|_| anyhow!("パスワードが長すぎます"))?,
        auth_method: if CONFIG.wifi_password.is_empty() {
            AuthMethod::None
        } else {
            AuthMethod::WPA2Personal
        },
        ..Default::default()
    }))?;
    wifi.start()?;
    info!("Wi-Fi 接続中: SSID={}", CONFIG.wifi_ssid);
    wifi.connect()?;
    wifi.wait_netif_up()?;
    // 省電力モードだとストリームがカクつくため無効化 (ピント調整用途なので消費電力は気にしない)
    unsafe {
        esp_idf_sys::esp_wifi_set_ps(esp_idf_sys::wifi_ps_type_t_WIFI_PS_NONE);
    }
    let ip = wifi.wifi().sta_netif().get_ip_info()?.ip;
    info!("Wi-Fi 接続完了: IP={}", ip);
    Ok(ip.to_string())
}

fn start_control_server(camera: Arc<Camera<'static>>) -> anyhow::Result<EspHttpServer<'static>> {
    let mut server = EspHttpServer::new(&HttpConfig {
        http_port: 80,
        ctrl_port: 32768,
        stack_size: 10240,
        ..Default::default()
    })?;

    let page = index_html();
    server.fn_handler::<anyhow::Error, _>("/", Method::Get, move |req| {
        req.into_response(200, None, &[("Content-Type", "text/html; charset=utf-8")])?
            .write_all(page.as_bytes())?;
        Ok(())
    })?;

    let cam = camera.clone();
    server.fn_handler::<anyhow::Error, _>("/status", Method::Get, move |req| {
        let sensor = cam.sensor();
        let body = format!(
            r#"{{"framesize":{},"quality":{},"bytes":{},"frames":{},"width":{},"height":{}}}"#,
            sensor.framesize(),
            sensor.quality(),
            LAST_BYTES.load(Ordering::Relaxed),
            FRAMES.load(Ordering::Relaxed),
            LAST_WIDTH.load(Ordering::Relaxed),
            LAST_HEIGHT.load(Ordering::Relaxed),
        );
        req.into_response(200, None, &[("Content-Type", "application/json")])?
            .write_all(body.as_bytes())?;
        Ok(())
    })?;

    let cam = camera.clone();
    server.fn_handler::<anyhow::Error, _>("/control", Method::Get, move |req| {
        let uri = req.uri().to_string();
        let var = query_param(&uri, "var");
        let val = query_param(&uri, "val").and_then(|v| v.parse::<i32>().ok());
        let sensor = cam.sensor();
        let result = match (var, val) {
            (Some("framesize"), Some(v))
                if FRAME_SIZES.iter().any(|(_, fs)| *fs as i32 == v) =>
            {
                sensor.set_framesize(v as framesize_t).map_err(|e| anyhow!("{:?}", e))
            }
            (Some("quality"), Some(v)) if QUALITY_RANGE.contains(&v) => {
                sensor.set_quality(v).map_err(|e| anyhow!("{:?}", e))
            }
            _ => Err(anyhow!("不正なパラメータ: {}", uri)),
        };
        match result {
            Ok(()) => {
                info!("設定変更: {}", uri);
                req.into_ok_response()?.write_all(b"OK")?;
            }
            Err(e) => {
                warn!("設定変更失敗: {:?}", e);
                req.into_response(400, None, &[])?
                    .write_all(format!("{}", e).as_bytes())?;
            }
        }
        Ok(())
    })?;

    let cam = camera;
    server.fn_handler::<anyhow::Error, _>("/capture", Method::Get, move |req| {
        // ストリームを見ていない間はバッファに古いフレームが溜まっている。
        // そのまま返すと設定変更前の画像になるため、バッファ数ぶん捨ててから撮る
        // FrameBuffer は drop 時に fb_return するため、明示的に返却しない (二重返却になる)
        for _ in 0..FB_COUNT {
            drop(cam.get_framebuffer());
        }
        let Some(fb) = cam.get_framebuffer() else {
            req.into_response(500, None, &[])?
                .write_all(b"frame capture failed")?;
            return Ok(());
        };
        let result = req
            .into_response(
                200,
                None,
                &[
                    ("Content-Type", "image/jpeg"),
                    ("Content-Disposition", "inline; filename=capture.jpg"),
                ],
            )
            .and_then(|mut resp| resp.write_all(fb.data()));
        drop(fb);
        result?;
        Ok(())
    })?;

    Ok(server)
}

fn start_stream_server(camera: Arc<Camera<'static>>) -> anyhow::Result<EspHttpServer<'static>> {
    let mut server = EspHttpServer::new(&HttpConfig {
        http_port: 81,
        ctrl_port: 32769,
        stack_size: 10240,
        ..Default::default()
    })?;

    server.fn_handler::<anyhow::Error, _>("/stream", Method::Get, move |req| {
        let mut resp = req.into_response(
            200,
            None,
            &[
                ("Content-Type", "multipart/x-mixed-replace;boundary=frame"),
                ("Access-Control-Allow-Origin", "*"),
            ],
        )?;
        info!("ストリーム開始");
        loop {
            let Some(fb) = camera.get_framebuffer() else {
                warn!("フレーム取得失敗");
                FreeRtos::delay_ms(10);
                continue;
            };
            let data = fb.data();
            LAST_BYTES.store(data.len() as u32, Ordering::Relaxed);
            LAST_WIDTH.store(fb.width() as u32, Ordering::Relaxed);
            LAST_HEIGHT.store(fb.height() as u32, Ordering::Relaxed);
            FRAMES.fetch_add(1, Ordering::Relaxed);
            let header = format!(
                "--frame\r\nContent-Type: image/jpeg\r\nContent-Length: {}\r\n\r\n",
                data.len()
            );
            let result = resp
                .write_all(header.as_bytes())
                .and_then(|_| resp.write_all(data))
                .and_then(|_| resp.write_all(b"\r\n"));
            drop(fb); // 次のフレームを待つ前にバッファを返す
            if result.is_err() {
                // ブラウザ側でタブを閉じた等
                info!("ストリーム終了");
                return Ok(());
            }
        }
    })?;

    Ok(server)
}

fn query_param<'a>(uri: &'a str, key: &str) -> Option<&'a str> {
    uri.split_once('?')?.1.split('&').find_map(|kv| {
        let (k, v) = kv.split_once('=')?;
        (k == key).then_some(v)
    })
}

fn index_html() -> String {
    let options: String = FRAME_SIZES
        .iter()
        .map(|(name, fs)| format!(r#"<option value="{}">{}</option>"#, fs, name))
        .collect();
    INDEX_HTML.replace("{{OPTIONS}}", &options)
}

const INDEX_HTML: &str = r#"<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Timer Camera ピント調整</title>
<style>
body{font-family:sans-serif;margin:8px;background:#111;color:#eee}
.row{margin:6px 0}
button,select{font-size:14px}
#v{max-width:100%;display:block;margin-top:8px}
#v.full{max-width:none}
b{font-variant-numeric:tabular-nums}
.note{color:#aaa;font-size:12px}
</style></head><body>
<h3>Timer Camera ピント調整</h3>
<div class="row">解像度 <select id="fs">{{OPTIONS}}</select>
 画質 <input id="q" type="range" min="4" max="63" value="12"> <b id="qv">12</b>
 <span class="note">(小さいほど高画質)</span></div>
<div class="row"><label><input id="full" type="checkbox"> 等倍表示</label>
 <a href="/capture" target="_blank"><button>静止画を開く</button></a></div>
<div class="row">JPEG <b id="b">-</b> bytes / 最大 <b id="mx">-</b>
 <button id="rst">最大値リセット</button> <b id="res">-</b> <b id="fps">-</b> fps</div>
<div class="note">ピントが合うほど細部が増えて JPEG が大きくなる。解像度と画質を固定し、レンズを回して「最大」が更新される位置を探す。</div>
<img id="v">
<script>
const $=id=>document.getElementById(id);
$('v').src='http://'+location.hostname+':81/stream';
let mx=0,lastF=null,lastT=0;
function resetMax(){mx=0;$('mx').textContent='-';}
async function ctl(k,v){const r=await fetch('/control?var='+k+'&val='+v);if(!r.ok)alert(await r.text());resetMax();}
$('fs').onchange=e=>ctl('framesize',e.target.value);
$('q').oninput=e=>{$('qv').textContent=e.target.value;};
$('q').onchange=e=>ctl('quality',e.target.value);
$('full').onchange=e=>$('v').classList.toggle('full',e.target.checked);
$('rst').onclick=resetMax;
async function poll(init){
 try{
  const s=await (await fetch('/status')).json();
  if(init){$('fs').value=s.framesize;$('q').value=s.quality;$('qv').textContent=s.quality;}
  $('b').textContent=s.bytes;
  if(s.bytes>mx){mx=s.bytes;$('mx').textContent=mx;}
  $('res').textContent=s.width+'x'+s.height;
  const t=performance.now();
  if(lastF!==null)$('fps').textContent=((s.frames-lastF)*1000/(t-lastT)).toFixed(1);
  lastF=s.frames;lastT=t;
 }catch(e){}
}
poll(true);setInterval(poll,500);
</script></body></html>
"#;
