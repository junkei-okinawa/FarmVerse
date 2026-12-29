//! ESP-NOW 検証用データ送信プログラム (XIAO ESP32-C6)
//!
//! 温度センサーと同じ HASH + EOF フレームを、擬似データで一定間隔に送り続ける。
//! サーバー移行の stg 検証 (docs/2_ServerMigration/03_アプリ移行設計.md) で、
//! センサーの実機を用意せずに受信経路 (ESP-NOW → ドングル → USB → 受信アプリ) を確認するために使う。
//!
//! - 送信結果 (MAC 層の ACK 有無) を毎回ログに出す → ドングルまで電波が届いているかが分かる
//! - ドングルから返ってくるデータ (サーバーのスリープ指示) もログに出す → 双方向経路を確認できる
//! - Deep Sleep は使わない (USB 接続のままログを見続ける前提)

use std::sync::atomic::{AtomicU32, Ordering};

use anyhow::Result;
use esp_idf_svc::{
    espnow::{EspNow, PeerInfo, SendStatus},
    eventloop::EspSystemEventLoop,
    hal::{delay::FreeRtos, peripherals::Peripherals},
    nvs::EspDefaultNvsPartition,
    wifi::{AuthMethod, BlockingWifi, ClientConfiguration, Configuration, EspWifi, WifiDeviceId},
};
use espnow_test_sender::{
    format_hash_payload, parse_mac, synthetic_temp, synthetic_voltage_percent, EOF_MARKER,
};
use log::{info, warn};

#[toml_cfg::toml_config]
struct Config {
    /// 送信間隔 (秒)
    #[default(30)]
    interval_s: u32,
    /// ESP-NOW 送信先 MAC アドレス (既定: stg ドングル)
    #[default("24:EC:4A:CA:5E:BC")]
    receiver_mac: &'static str,
    /// ESP-NOW チャンネル番号 (0 = 現在の STA チャンネル、1-13 = 固定)
    #[default(1)]
    wifi_channel: u8,
    /// 擬似温度の基準値 (℃)
    #[default(20.0)]
    base_temp_c: f32,
}

static TX_OK: AtomicU32 = AtomicU32::new(0);
static TX_FAIL: AtomicU32 = AtomicU32::new(0);
static RX_COUNT: AtomicU32 = AtomicU32::new(0);

fn main() -> Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();

    if CONFIG.wifi_channel > 13 {
        anyhow::bail!("cfg.toml: wifi_channel は 0..=13 で設定してください (got {})", CONFIG.wifi_channel);
    }
    let peer_mac = parse_mac(CONFIG.receiver_mac)
        .ok_or_else(|| anyhow::anyhow!("cfg.toml の receiver_mac が不正 (形式: XX:XX:XX:XX:XX:XX)"))?;

    info!(
        "ESP-NOW test sender starting (receiver={}, channel={}, interval={}s)",
        CONFIG.receiver_mac, CONFIG.wifi_channel, CONFIG.interval_s
    );

    let peripherals = Peripherals::take()?;
    let sysloop = EspSystemEventLoop::take()?;
    let nvs = EspDefaultNvsPartition::take()?;

    // WiFi を STA モードで起動する (AP には接続しない。ESP-NOW の送受信に必要なだけ)
    let mut wifi = BlockingWifi::wrap(EspWifi::new(peripherals.modem, sysloop.clone(), Some(nvs))?, sysloop)?;
    wifi.set_configuration(&Configuration::Client(ClientConfiguration {
        ssid: "".try_into().unwrap(),
        password: "".try_into().unwrap(),
        auth_method: AuthMethod::None,
        ..Default::default()
    }))?;
    wifi.start()?;

    unsafe {
        esp_idf_svc::sys::esp!(esp_idf_svc::sys::esp_wifi_set_ps(
            esp_idf_svc::sys::wifi_ps_type_t_WIFI_PS_NONE
        ))?;
        // 固定チャンネル指定時は無線のチャンネル自体を合わせる (peer の channel と現在のチャンネルが
        // 異なると esp_now_send が失敗するため)
        if CONFIG.wifi_channel != 0 {
            esp_idf_svc::sys::esp!(esp_idf_svc::sys::esp_wifi_set_channel(
                CONFIG.wifi_channel,
                esp_idf_svc::sys::wifi_second_chan_t_WIFI_SECOND_CHAN_NONE
            ))?;
        }
    }

    let mac = wifi.wifi().sta_netif().get_mac()?;
    info!(
        "Device MAC: {:02X}:{:02X}:{:02X}:{:02X}:{:02X}:{:02X}  ← サーバー側の mac_address タグになる",
        mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]
    );

    let esp_now = EspNow::take()?;

    // 送信結果: SUCCESS = ドングルが MAC 層で ACK を返した (電波・チャンネル・宛先 MAC が正しい)
    esp_now.register_send_cb(|_mac, status| match status {
        SendStatus::SUCCESS => {
            TX_OK.fetch_add(1, Ordering::Relaxed);
        }
        SendStatus::FAIL => {
            TX_FAIL.fetch_add(1, Ordering::Relaxed);
            warn!("ESP-NOW TX: FAIL (ドングル未起動・チャンネル不一致・距離が遠い のいずれか)");
        }
    })?;

    // 受信: サーバーがドングル経由で返すスリープ指示などを表示する
    esp_now.register_recv_cb(|info, data| {
        RX_COUNT.fetch_add(1, Ordering::Relaxed);
        let src = info.src_addr;
        info!(
            "ESP-NOW RX from {:02X}:{:02X}:{:02X}:{:02X}:{:02X}:{:02X} ({} bytes): {:?}",
            src[0], src[1], src[2], src[3], src[4], src[5],
            data.len(),
            String::from_utf8_lossy(data)
        );
    })?;

    esp_now.add_peer(PeerInfo {
        peer_addr: peer_mac,
        channel: CONFIG.wifi_channel,
        ifidx: WifiDeviceId::Sta.into(),
        encrypt: false,
        ..Default::default()
    })?;

    let mut seq: u32 = 0;
    loop {
        let temp = synthetic_temp(CONFIG.base_temp_c, seq);
        let volt = synthetic_voltage_percent(seq);
        let payload = format_hash_payload(temp, volt);

        info!("[#{}] send HASH TEMP={:.1} VOLT={}", seq, temp, volt);
        if let Err(e) = esp_now.send(peer_mac, payload.as_bytes()) {
            warn!("HASH send error: {:?}", e);
        }
        FreeRtos::delay_ms(50);
        if let Err(e) = esp_now.send(peer_mac, EOF_MARKER) {
            warn!("EOF send error: {:?}", e);
        }

        // ACK コールバックとサーバーからの返信を待ってから集計を出す
        FreeRtos::delay_ms(2_000);
        info!(
            "[#{}] TX ok={} fail={} / RX={}",
            seq,
            TX_OK.load(Ordering::Relaxed),
            TX_FAIL.load(Ordering::Relaxed),
            RX_COUNT.load(Ordering::Relaxed)
        );

        seq = seq.wrapping_add(1);
        FreeRtos::delay_ms(CONFIG.interval_s.saturating_mul(1_000).saturating_sub(2_050));
    }
}
