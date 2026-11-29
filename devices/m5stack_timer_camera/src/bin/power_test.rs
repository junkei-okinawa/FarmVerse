//! 電源まわりの確認用: LED、OV3660 の SCCB ソフトスタンバイ、BM8563 による起床と待機電流。
//!
//! 起動ごとに次の段階を順に実行する。INA226 で電流を見ると、各段階が時間で区別できる。
//!
//! | 段階 | 時間 | LED | 内容 |
//! |---|---|---|---|
//! | P1 動作中 | 5 秒 | 点灯 | 撮影し続ける |
//! | P2 スタンバイ | 約 5 秒 | 消灯 | 0x3008=0x42。フレームが止まることを確認 |
//! | P3 復帰 | 1 秒前後 | 点滅 | 0x3008=0x02。撮影が戻ることを確認 |
//! | P4 待機 | 5 秒 | 消灯 | カメラは動作のまま。BM8563 のタイマー (3 秒) の TF を I2C で監視 |
//! | スリープ | 20 秒 | 消灯 | 下の B → C → A を起動ごとに順に回す |
//!
//! - B: ディープスリープ + カメラスタンバイ (G33 を HIGH のまま保持)
//! - C: ディープスリープ + カメラ動作のまま (G33 を HIGH のまま保持)
//! - A: G33 を LOW にして電源オフ。BM8563 の INT (RTC_ALM) が PWR_EN を引いて電源が入り直す
//!
//! 起床はどれも BM8563 のタイマー割り込み。RTC_ALM は GPIO37 にもつながっているので、
//! B/C と、電源が切れなかった A は GPIO37 の ext0 でディープスリープから起きる。
//! ただし GPIO37 は R24 で VBAT_IN に引き上げられているため、電池がないと常に LOW になる。
//! その場合は ext0 を使わず ESP32 のタイマーで起き、RTC による起床は「未確認」になる。
//! 回路図: https://m5stack-doc.oss-cn-shenzhen.aliyuncs.com/1042/Sch_M5TimerCAM.pdf

use std::sync::atomic::{AtomicU32, Ordering};

use esp_camera_rs::Camera;
use esp_idf_svc::hal::{
    delay::{FreeRtos, BLOCK},
    gpio::PinDriver,
    i2c::{I2cConfig, I2cDriver},
    peripherals::Peripherals,
    units::Hertz,
};
use esp_idf_sys::camera::framesize_t_FRAMESIZE_SVGA;
use log::{error, info, warn};
use m5stack_timer_camera::init;

const BM8563_ADDR: u8 = 0x51;
const REG_CTRL2: u8 = 0x01;
/// 秒 (BCD)。bit7 は VL (電圧低下フラグ)
const REG_SECONDS: u8 = 0x02;
const SECONDS_VL: u8 = 0x80;
const REG_TIMER_CTRL: u8 = 0x0E;
const REG_TIMER: u8 = 0x0F;
/// CTRL2: TIE (タイマー割り込み有効)
const CTRL2_TIE: u8 = 0x01;
/// CTRL2: TF (タイマーフラグ)。立っている間 INT が LOW になる
const CTRL2_TF: u8 = 0x04;
/// TIMER_CTRL: TE=1, 1Hz
const TIMER_ENABLE_1HZ: u8 = 0x82;
/// TIMER_CTRL: TE=0, 1/60Hz (停止時はこれが最小消費)
const TIMER_DISABLE: u8 = 0x03;

const OV3660_REG_SYSTEM_CTRL0: i32 = 0x3008;
const OV3660_CTRL_RUN: i32 = 0x02;
const OV3660_CTRL_STANDBY: i32 = 0x42;

const SLEEP_SECONDS: u8 = 20;
/// P4 で BM8563 のタイマー自体を確かめる秒数
const RTC_CHECK_SECONDS: u8 = 3;
/// BM8563 が起こさなかった場合の保険 (ディープスリープのみ有効)
const FALLBACK_WAKE_SECONDS: u64 = 60;
const GPIO_BAT_HOLD: i32 = 33;
const GPIO_RTC_INT: i32 = 37;

/// 次に使うスリープの種類 (0=B, 1=C, 2=A)。ディープスリープでは保持され、電源オフで 0 に戻る
#[link_section = ".rtc.data"]
static NEXT_SLEEP: AtomicU32 = AtomicU32::new(0);
#[link_section = ".rtc.data"]
static BOOT_COUNT: AtomicU32 = AtomicU32::new(0);
/// スリープに入った時刻 (エポックミリ秒の下位 32bit)。起床時に実際のスリープ時間を出すため
#[link_section = ".rtc.data"]
static SLEEP_START_MS: AtomicU32 = AtomicU32::new(0);

fn main() -> anyhow::Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();

    let wake_cause = unsafe { esp_idf_sys::esp_sleep_get_wakeup_cause() };
    let reset_reason = unsafe { esp_idf_sys::esp_reset_reason() };
    let boot = BOOT_COUNT.fetch_add(1, Ordering::Relaxed) + 1;
    info!(
        "===== 起動 #{} wake_cause={} ({}) reset_reason={} =====",
        boot,
        wake_cause,
        wake_cause_name(wake_cause),
        reset_reason
    );
    if wake_cause != esp_idf_sys::esp_sleep_source_t_ESP_SLEEP_WAKEUP_UNDEFINED {
        let slept = now_ms().wrapping_sub(SLEEP_START_MS.load(Ordering::Relaxed));
        info!("実際のスリープ時間: {:.1} 秒", f64::from(slept) / 1000.0);
    }

    let peripherals = Peripherals::take()?;
    let board = init(peripherals.pins, framesize_t_FRAMESIZE_SVGA, 1)?;
    // ディープスリープ中に G33 を HIGH で保持していた場合、ここで保持を解除する。
    // init で出力レジスタを HIGH にしてから解除するので、LOW に落ちる瞬間はない
    unsafe {
        esp_idf_sys::gpio_hold_dis(GPIO_BAT_HOLD);
    }
    let mut led = board.led;
    let mut bat_hold = board.bat_hold;
    let camera = board.camera;

    let mut i2c = I2cDriver::new(
        peripherals.i2c0,
        board.rtc_sda,
        board.rtc_scl,
        &I2cConfig::new().baudrate(Hertz(100_000)),
    )?;
    // GPIO37 (RTC_ALM) は R24 (100k) で VBAT_IN に引き上げられている。
    // 電池がないと VBAT_IN が 0V 付近になり、割り込みがなくても LOW になる
    let int_pin = PinDriver::input(board.rtc_int)?;
    let int_level = int_pin.is_high();
    let ctrl2 = rtc_read(&mut i2c, REG_CTRL2)?;
    let vl = rtc_read(&mut i2c, REG_SECONDS)? & SECONDS_VL != 0;
    info!(
        "BM8563: VL={} (true なら BM8563 の電源が一度下がり、時計の値は保証されない)",
        vl
    );
    info!(
        "BM8563: CTRL2=0x{:02X} (TF={}) GPIO37(RTC_ALM) HIGH={}",
        ctrl2,
        ctrl2 & CTRL2_TF != 0,
        int_level
    );
    // G33 を HIGH にしたので、RTC の割り込みを解除しても電源は落ちない
    rtc_stop_timer(&mut i2c)?;

    // P1: 動作中
    info!("[P1] 動作中: LED 点灯、5 秒間撮影し続ける");
    led.set_high()?;
    let (frames, bytes) = capture_for(&camera, 5000);
    info!("[P1] {} フレーム (最後 {} bytes)", frames, bytes);

    // P2: SCCB ソフトスタンバイ
    led.set_low()?;
    info!("[P2] スタンバイ: 0x3008=0x{:02X} を書き込む", OV3660_CTRL_STANDBY);
    let sensor = camera.sensor();
    sensor.set_reg(OV3660_REG_SYSTEM_CTRL0, 0xFF, OV3660_CTRL_STANDBY)?;
    let readback = sensor.get_reg(OV3660_REG_SYSTEM_CTRL0, 0xFF)?;
    info!("[P2] 読み戻し 0x3008=0x{:02X}", readback);
    // 撮影済みのバッファを捨ててから、新しいフレームが来ないことを確かめる。
    // FrameBuffer は drop 時に fb_return する (明示的に呼ぶと二重返却になる)
    drop(camera.get_framebuffer());
    match camera.get_framebuffer() {
        Some(fb) => {
            warn!("[P2] スタンバイ中なのにフレームが来た ({} bytes)", fb.data().len());
        }
        None => info!("[P2] フレームが来ない (スタンバイ OK)"),
    }

    // P3: 復帰
    info!("[P3] 復帰: 0x3008=0x{:02X} を書き込む", OV3660_CTRL_RUN);
    sensor.set_reg(OV3660_REG_SYSTEM_CTRL0, 0xFF, OV3660_CTRL_RUN)?;
    let mut resumed = 0;
    for _ in 0..3 {
        led.toggle()?;
        if let Some(fb) = camera.get_framebuffer() {
            resumed += 1;
            info!("[P3] 復帰後フレーム {} bytes", fb.data().len());
        }
    }
    led.set_low()?;
    if resumed == 3 {
        info!("[P3] 復帰 OK (3/3)");
    } else {
        error!("[P3] 復帰後のフレームが足りない ({}/3)", resumed);
    }

    // P4: 待機 (カメラ動作のまま)。INT ピンを使わずに BM8563 のタイマー自体を確かめる
    info!("[P4] 待機: 5 秒 (カメラ動作のまま)。BM8563 タイマー {} 秒の TF を I2C で監視", RTC_CHECK_SECONDS);
    rtc_write(&mut i2c, REG_TIMER_CTRL, TIMER_DISABLE)?;
    rtc_write(&mut i2c, REG_CTRL2, 0x00)?; // TIE=0: INT は出さずフラグだけ立てる
    rtc_write(&mut i2c, REG_TIMER, RTC_CHECK_SECONDS)?;
    rtc_write(&mut i2c, REG_TIMER_CTRL, TIMER_ENABLE_1HZ)?;
    let rtc_sec_start = rtc_seconds(&mut i2c)?;
    let p4_start = std::time::Instant::now();
    let mut tf_at = None;
    while p4_start.elapsed().as_millis() < 5000 {
        if tf_at.is_none() && rtc_read(&mut i2c, REG_CTRL2)? & CTRL2_TF != 0 {
            tf_at = Some(p4_start.elapsed());
        }
        FreeRtos::delay_ms(50);
    }
    let rtc_sec_end = rtc_seconds(&mut i2c)?;
    info!(
        "[P4] BM8563 の秒: {} → {} (ESP32 で {:.2} 秒の間に {} 秒進んだ)",
        rtc_sec_start,
        rtc_sec_end,
        p4_start.elapsed().as_secs_f32(),
        (rtc_sec_end + 60 - rtc_sec_start) % 60
    );
    rtc_stop_timer(&mut i2c)?;
    match tf_at {
        // 1Hz のカウントダウンは開始位相によって最大 1 秒短くなる
        Some(t) => info!("[P4] BM8563 タイマー OK: {} 秒設定で {:.2} 秒後に TF", RTC_CHECK_SECONDS, t.as_secs_f32()),
        None => error!("[P4] BM8563 タイマー NG: 5 秒待っても TF が立たない"),
    }

    // スリープ
    let mode = NEXT_SLEEP.load(Ordering::Relaxed) % 3;
    NEXT_SLEEP.store((mode + 1) % 3, Ordering::Relaxed);
    rtc_start_timer(&mut i2c, SLEEP_SECONDS)?;
    let int_high = int_pin.is_high();
    drop(int_pin);
    if int_high {
        info!("GPIO37 (RTC_ALM) は HIGH。BM8563 の INT (GPIO37, ext0) で起床する");
        unsafe {
            esp_idf_sys::esp_sleep_enable_ext0_wakeup(GPIO_RTC_INT, 0);
        }
    } else {
        // ext0 を有効にすると即座に起きてしまう。電池なしの USB 給電で起きる
        warn!(
            "GPIO37 (RTC_ALM) が LOW (電池なしで VBAT_IN が 0V?)。RTC 起床は確認できないので ESP32 タイマー {} 秒で起床する",
            SLEEP_SECONDS
        );
        unsafe {
            esp_idf_sys::esp_sleep_enable_timer_wakeup(u64::from(SLEEP_SECONDS) * 1_000_000);
        }
    }

    match mode {
        0 | 1 => {
            if mode == 0 {
                sensor.set_reg(OV3660_REG_SYSTEM_CTRL0, 0xFF, OV3660_CTRL_STANDBY)?;
                info!("[B] ディープスリープ + カメラスタンバイ ({} 秒)", SLEEP_SECONDS);
            } else {
                info!("[C] ディープスリープ + カメラ動作のまま ({} 秒)", SLEEP_SECONDS);
            }
            unsafe {
                // ESP32 のタイマー起床は 1 つしか設定できない (後から設定した値で上書きされる)。
                // GPIO37 が LOW の場合はすでに SLEEP_SECONDS で設定済みなので、保険は ext0 のときだけ
                if int_high {
                    esp_idf_sys::esp_sleep_enable_timer_wakeup(FALLBACK_WAKE_SECONDS * 1_000_000);
                }
                esp_idf_sys::gpio_hold_en(GPIO_BAT_HOLD);
                esp_idf_sys::gpio_deep_sleep_hold_en();
            }
        }
        _ => {
            sensor.set_reg(OV3660_REG_SYSTEM_CTRL0, 0xFF, OV3660_CTRL_STANDBY)?;
            info!(
                "[A] G33=LOW で電源オフ ({} 秒後に RTC で起動)。USB 給電中は切れずにディープスリープになる",
                SLEEP_SECONDS
            );
            FreeRtos::delay_ms(50); // ログを出し切る
            bat_hold.set_low()?;
            // 電源が切れなかった場合 (USB 給電中) は、ここからディープスリープに入る
            FreeRtos::delay_ms(200);
            info!("[A] 電源が切れなかった (外部給電中)。ディープスリープに入る");
        }
    }
    SLEEP_START_MS.store(now_ms(), Ordering::Relaxed);
    FreeRtos::delay_ms(50);
    unsafe { esp_idf_sys::esp_deep_sleep_start() }
}

/// 現在時刻 (エポックミリ秒の下位 32bit)。ESP32 のシステム時刻はディープスリープ中も進む
fn now_ms() -> u32 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_millis() as u32)
        .unwrap_or(0)
}

/// 指定時間撮影し続け、(フレーム数, 最後のフレームのバイト数) を返す
fn capture_for(camera: &Camera<'static>, ms: u64) -> (u32, usize) {
    let start = std::time::Instant::now();
    let mut frames = 0;
    let mut last = 0;
    while start.elapsed().as_millis() < u128::from(ms) {
        if let Some(fb) = camera.get_framebuffer() {
            frames += 1;
            last = fb.data().len();
        }
    }
    (frames, last)
}

fn rtc_read(i2c: &mut I2cDriver<'_>, reg: u8) -> anyhow::Result<u8> {
    let mut buf = [0u8];
    i2c.write_read(BM8563_ADDR, &[reg], &mut buf, BLOCK)?;
    Ok(buf[0])
}

/// BM8563 の秒 (0-59) を読む
fn rtc_seconds(i2c: &mut I2cDriver<'_>) -> anyhow::Result<u8> {
    let bcd = rtc_read(i2c, REG_SECONDS)? & 0x7F;
    Ok((bcd >> 4) * 10 + (bcd & 0x0F))
}

fn rtc_write(i2c: &mut I2cDriver<'_>, reg: u8, value: u8) -> anyhow::Result<()> {
    i2c.write(BM8563_ADDR, &[reg, value], BLOCK)?;
    Ok(())
}

/// タイマーを止めて TF を消し、INT を解放する
fn rtc_stop_timer(i2c: &mut I2cDriver<'_>) -> anyhow::Result<()> {
    rtc_write(i2c, REG_TIMER_CTRL, TIMER_DISABLE)?;
    rtc_write(i2c, REG_CTRL2, 0x00)?;
    Ok(())
}

/// `seconds` 秒後に INT を LOW にする (TF が立つと INT が LOW のまま保持される)
fn rtc_start_timer(i2c: &mut I2cDriver<'_>, seconds: u8) -> anyhow::Result<()> {
    rtc_write(i2c, REG_TIMER_CTRL, TIMER_DISABLE)?;
    rtc_write(i2c, REG_CTRL2, 0x00)?;
    rtc_write(i2c, REG_TIMER, seconds)?;
    rtc_write(i2c, REG_TIMER_CTRL, TIMER_ENABLE_1HZ)?;
    rtc_write(i2c, REG_CTRL2, CTRL2_TIE)?;
    info!(
        "BM8563: タイマー {} 秒 (CTRL2=0x{:02X}, TIMER_CTRL=0x{:02X})",
        seconds,
        rtc_read(i2c, REG_CTRL2)?,
        rtc_read(i2c, REG_TIMER_CTRL)?
    );
    Ok(())
}

fn wake_cause_name(cause: esp_idf_sys::esp_sleep_source_t) -> &'static str {
    match cause {
        esp_idf_sys::esp_sleep_source_t_ESP_SLEEP_WAKEUP_UNDEFINED => "起床ではない (電源投入/リセット)",
        esp_idf_sys::esp_sleep_source_t_ESP_SLEEP_WAKEUP_EXT0 => "EXT0 = GPIO37 (RTC)",
        esp_idf_sys::esp_sleep_source_t_ESP_SLEEP_WAKEUP_TIMER => "ESP32 タイマー (保険)",
        _ => "その他",
    }
}
