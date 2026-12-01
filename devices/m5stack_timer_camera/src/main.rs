//! M5Stack Timer Camera (U082, 無印) の動作確認用ファームウェア。
//!
//! 1. ボード初期化 (BAT_HOLD, LED, PSRAM, カメラ) — `m5stack_timer_camera::init`
//! 2. 数枚撮影して JPEG の妥当性をログに出す
//! 3. 1 枚を base64 でシリアルに出力する (tools/dump_jpeg.py で JPEG に戻せる)

use esp_idf_svc::hal::{delay::FreeRtos, peripherals::Peripherals};
use esp_idf_sys::camera::framesize_t_FRAMESIZE_SVGA;
use log::{error, info};
use m5stack_timer_camera::{heartbeat, init};

const CAPTURE_COUNT: usize = 5;

fn main() -> anyhow::Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();

    let peripherals = Peripherals::take()?;
    let mut board = match init(peripherals.pins, framesize_t_FRAMESIZE_SVGA, 1) {
        Ok(b) => b,
        Err(e) => {
            error!("{:?}", e);
            // 初期化に失敗しても電源保持のため停止はしない
            loop {
                FreeRtos::delay_ms(1000);
            }
        }
    };
    let camera = &board.camera;

    for i in 1..=CAPTURE_COUNT {
        match camera.get_framebuffer() {
            Some(fb) => {
                let data = fb.data();
                let soi = data.len() >= 2 && data[0] == 0xFF && data[1] == 0xD8;
                let eoi = data.len() >= 2
                    && data[data.len() - 2] == 0xFF
                    && data[data.len() - 1] == 0xD9;
                info!(
                    "撮影 {}/{}: {}x{} {} bytes SOI={} EOI={}",
                    i,
                    CAPTURE_COUNT,
                    fb.width(),
                    fb.height(),
                    data.len(),
                    soi,
                    eoi
                );
                // FrameBuffer は drop 時に fb_return する (明示的に呼ぶと二重返却になる)
            }
            None => error!("撮影 {}/{}: フレーム取得失敗", i, CAPTURE_COUNT),
        }
        FreeRtos::delay_ms(500);
    }

    // 画像の中身を Mac 側で確認するため、1 枚を base64 でシリアルに出力する
    // (tools/dump_jpeg.py が BEGIN/END の間を JPEG に戻す)
    match camera.get_framebuffer() {
        Some(fb) => {
            let data = fb.data();
            println!("-----BEGIN JPEG {}x{} {}-----", fb.width(), fb.height(), data.len());
            for chunk in data.chunks(57) {
                println!("{}", base64_encode(chunk));
            }
            println!("-----END JPEG-----");
        }
        None => error!("画像ダンプ用のフレーム取得失敗"),
    }

    info!("動作確認完了");
    heartbeat(&mut board.led);
}

/// 依存クレートを増やさないための最小限の base64 エンコーダー
fn base64_encode(input: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(input.len().div_ceil(3) * 4);
    for chunk in input.chunks(3) {
        let b = [chunk[0], *chunk.get(1).unwrap_or(&0), *chunk.get(2).unwrap_or(&0)];
        let n = (u32::from(b[0]) << 16) | (u32::from(b[1]) << 8) | u32::from(b[2]);
        out.push(TABLE[(n >> 18) as usize & 63] as char);
        out.push(TABLE[(n >> 12) as usize & 63] as char);
        out.push(if chunk.len() > 1 { TABLE[(n >> 6) as usize & 63] as char } else { '=' });
        out.push(if chunk.len() > 2 { TABLE[n as usize & 63] as char } else { '=' });
    }
    out
}
