//! M5Stack Timer Camera (U082, 無印) の動作確認用ファームウェア。
//!
//! 1. BAT_HOLD (G33) を HIGH にして、バッテリー駆動でも電源を保持する
//! 2. LED (G2) を点滅させる
//! 3. PSRAM の容量をログに出す
//! 4. カメラ (OV3660 想定) を初期化して PID を確認し、数枚撮影して JPEG の妥当性をログに出す
//!
//! ピン配置: https://docs.m5stack.com/en/unit/timercam

use esp_camera_rs::{Camera, CameraParams};
use esp_idf_svc::hal::{delay::FreeRtos, gpio::PinDriver, peripherals::Peripherals};
use esp_idf_sys::camera::{
    camera_fb_location_t_CAMERA_FB_IN_PSRAM, framesize_t_FRAMESIZE_SVGA,
};
use log::{error, info, warn};

const OV3660_PID: u16 = 0x3660;
const CAPTURE_COUNT: usize = 5;

fn main() -> anyhow::Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();

    let peripherals = Peripherals::take()?;
    let pins = peripherals.pins;

    // 電源保持は他の処理より先に行う (バッテリー駆動時は PWR ボタンを離すと電源が落ちるため)
    let mut bat_hold = PinDriver::output(pins.gpio33)?;
    bat_hold.set_high()?;
    info!("BAT_HOLD (G33) = HIGH");

    let mut led = PinDriver::output(pins.gpio2)?;
    for _ in 0..3 {
        led.set_high()?;
        FreeRtos::delay_ms(150);
        led.set_low()?;
        FreeRtos::delay_ms(150);
    }
    info!("LED (G2) 点滅完了");

    let psram_total =
        unsafe { esp_idf_sys::heap_caps_get_total_size(esp_idf_sys::MALLOC_CAP_SPIRAM) };
    let psram_free =
        unsafe { esp_idf_sys::heap_caps_get_free_size(esp_idf_sys::MALLOC_CAP_SPIRAM) };
    info!("PSRAM: total={} bytes, free={} bytes", psram_total, psram_free);
    if psram_total == 0 {
        warn!("PSRAM が認識されていません");
    }

    let params = CameraParams::new()
        .set_reset_pin(pins.gpio15)
        .set_clock_pin(pins.gpio27)
        .set_sda_pin(pins.gpio25)
        .set_scl_pin(pins.gpio23)
        .set_d0_pin(pins.gpio32)
        .set_d1_pin(pins.gpio35)
        .set_d2_pin(pins.gpio34)
        .set_d3_pin(pins.gpio5)
        .set_d4_pin(pins.gpio39)
        .set_d5_pin(pins.gpio18)
        .set_d6_pin(pins.gpio36)
        .set_d7_pin(pins.gpio19)
        .set_vertical_sync_pin(pins.gpio22)
        .set_horizontal_reference_pin(pins.gpio26)
        .set_pixel_clock_pin(pins.gpio21)
        .set_xclk_freq_hz(20_000_000)
        .set_frame_size(framesize_t_FRAMESIZE_SVGA)
        .set_fb_location(camera_fb_location_t_CAMERA_FB_IN_PSRAM)
        .set_fb_count(1);

    let camera = match Camera::new(&params) {
        Ok(c) => c,
        Err(e) => {
            error!("カメラ初期化失敗: {:?}", e);
            heartbeat(&mut led);
        }
    };

    let sensor = camera.sensor();
    let pid = sensor.pid();
    info!(
        "センサー PID=0x{:04X} SCCB addr=0x{:02X} ({})",
        pid,
        sensor.sccb_addr(),
        if pid == OV3660_PID { "OV3660" } else { "OV3660 ではない" }
    );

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
                fb.fb_return();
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
            fb.fb_return();
        }
        None => error!("画像ダンプ用のフレーム取得失敗"),
    }

    info!("動作確認完了");
    heartbeat(&mut led);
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

/// 1 秒周期で LED を点滅させ続ける (ファームが生きていることの目印)
fn heartbeat<P: esp_idf_svc::hal::gpio::Pin>(
    led: &mut PinDriver<'_, P, esp_idf_svc::hal::gpio::Output>,
) -> ! {
    loop {
        let _ = led.set_high();
        FreeRtos::delay_ms(100);
        let _ = led.set_low();
        FreeRtos::delay_ms(900);
    }
}
