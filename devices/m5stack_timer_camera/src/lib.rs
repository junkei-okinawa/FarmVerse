//! M5Stack Timer Camera (U082, 無印) のボード初期化。
//!
//! ピン配置: https://docs.m5stack.com/en/unit/timercam

use esp_camera_rs::{Camera, CameraParams};
use esp_idf_svc::hal::{
    delay::FreeRtos,
    gpio::{Gpio12, Gpio14, Gpio2, Gpio33, Gpio37, Output, PinDriver, Pins},
};
use esp_idf_sys::camera::{camera_fb_location_t_CAMERA_FB_IN_PSRAM, framesize_t};
use log::{info, warn};

pub const OV3660_PID: u16 = 0x3660;

pub struct Board {
    pub camera: Camera<'static>,
    pub led: PinDriver<'static, Gpio2, Output>,
    /// drop すると電源保持が外れるため、Board ごと保持し続けること
    pub bat_hold: PinDriver<'static, Gpio33, Output>,
    /// BM8563 RTC の I2C (未設定のまま渡す)
    pub rtc_sda: Gpio12,
    pub rtc_scl: Gpio14,
    /// BM8563 の INT (RTC_ALM)。電源スイッチの PWR_EN にもダイオード経由でつながる
    pub rtc_int: Gpio37,
}

/// 電源保持 → LED 点滅 → PSRAM 確認 → カメラ初期化 の順に行う。
///
/// `frame_size` はフレームバッファの確保サイズも決める。後から `set_framesize` で
/// これより大きい解像度に切り替えるとバッファが足りなくなるため、使う最大解像度で初期化する。
pub fn init(pins: Pins, frame_size: framesize_t, fb_count: usize) -> anyhow::Result<Board> {
    // 電源保持は他の処理より先に行う (バッテリー駆動時は PWR ボタンを離すと電源が落ちるため)
    // 以降の初期化が `?` で失敗すると bat_hold が drop され、PinDriver の Drop がピンを無効化する。
    // そうなると G33 が R26 (100k) で LOW に落ち、電池駆動では電源が切れてエラーログも出せない。
    // ManuallyDrop で包み、失敗時もピンを HIGH のまま残す
    let mut bat_hold = std::mem::ManuallyDrop::new(PinDriver::output(pins.gpio33)?);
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
        .set_frame_size(frame_size)
        .set_fb_location(camera_fb_location_t_CAMERA_FB_IN_PSRAM)
        .set_fb_count(fb_count);

    let camera = Camera::new(&params).map_err(|e| anyhow::anyhow!("カメラ初期化失敗: {:?}", e))?;

    let sensor = camera.sensor();
    let pid = sensor.pid();
    info!(
        "センサー PID=0x{:04X} SCCB addr=0x{:02X} ({})",
        pid,
        sensor.sccb_addr(),
        if pid == OV3660_PID { "OV3660" } else { "OV3660 ではない" }
    );

    Ok(Board {
        camera,
        led,
        bat_hold: std::mem::ManuallyDrop::into_inner(bat_hold),
        rtc_sda: pins.gpio12,
        rtc_scl: pins.gpio14,
        rtc_int: pins.gpio37,
    })
}

/// 1 秒周期で LED を点滅させ続ける (ファームが生きていることの目印)
pub fn heartbeat(led: &mut PinDriver<'static, Gpio2, Output>) -> ! {
    loop {
        let _ = led.set_high();
        FreeRtos::delay_ms(100);
        let _ = led.set_low();
        FreeRtos::delay_ms(900);
    }
}
