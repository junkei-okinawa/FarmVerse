//! ハードウェア非依存ロジック (ホストで `cargo test` 可能)
//!
//! parse_mac / format_hash_payload は xiao_esp32c6_temp_sensor と同じ仕様。
//! 検証用プログラムが本番センサーのクレート (DS18B20 依存あり) に依存しないよう複製している。
//! ペイロード仕様を変更する場合は両方を揃えること。

/// ESP-NOW EOF フレームのペイロード
/// usb_cdc_receiver の detect_frame_type がこのバイト列で EOF を検出する
pub const EOF_MARKER: &[u8] = b"EOF!";

/// "XX:XX:XX:XX:XX:XX" 形式の文字列を [u8; 6] に変換する
pub fn parse_mac(s: &str) -> Option<[u8; 6]> {
    let parts: Vec<&str> = s.split(':').collect();
    if parts.len() != 6 {
        return None;
    }
    let mut mac = [0u8; 6];
    for (i, p) in parts.iter().enumerate() {
        if p.len() != 2 {
            return None;
        }
        mac[i] = u8::from_str_radix(p, 16).ok()?;
    }
    Some(mac)
}

/// ESP-NOW 送信用の HASH テキストペイロードを生成する (温度センサーと同一形式)
pub fn format_hash_payload(temp: f32, voltage_percent: u8) -> String {
    const DUMMY_HASH: &str =
        "0000000000000000000000000000000000000000000000000000000000000000";
    format!(
        "HASH:{},VOLT:{},TEMP:{:.1},TDS_VOLT:-999.0,2000/01/01 00:00:00.000",
        DUMMY_HASH, voltage_percent, temp
    )
}

/// 連番から擬似温度を生成する: base + (seq % 10) * 0.1
/// 10 送信周期でノコギリ波になるため、Grafana 上で検証データと一目で分かる
pub fn synthetic_temp(base_temp_c: f32, seq: u32) -> f32 {
    base_temp_c + (seq % 10) as f32 * 0.1
}

/// 連番から擬似電圧 (%) を生成する: 100 → 0 を繰り返す (255 は無効値なので出さない)
pub fn synthetic_voltage_percent(seq: u32) -> u8 {
    100 - (seq % 101) as u8
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_parse_mac_stg_dongle() {
        assert_eq!(
            parse_mac("24:EC:4A:CA:5E:BC"),
            Some([0x24, 0xEC, 0x4A, 0xCA, 0x5E, 0xBC])
        );
    }

    #[test]
    fn test_parse_mac_invalid() {
        assert_eq!(parse_mac("24:EC:4A:CA:5E"), None);
        assert_eq!(parse_mac("24-EC-4A-CA-5E-BC"), None);
        assert_eq!(parse_mac("GG:EC:4A:CA:5E:BC"), None);
    }

    #[test]
    fn test_payload_matches_temp_sensor_format() {
        assert_eq!(
            format_hash_payload(20.3, 76),
            "HASH:0000000000000000000000000000000000000000000000000000000000000000,\
             VOLT:76,TEMP:20.3,TDS_VOLT:-999.0,2000/01/01 00:00:00.000"
        );
    }

    #[test]
    fn test_synthetic_temp_sawtooth() {
        assert_eq!(synthetic_temp(20.0, 0), 20.0);
        assert!((synthetic_temp(20.0, 9) - 20.9).abs() < 1e-4);
        assert_eq!(synthetic_temp(20.0, 10), 20.0);
    }

    #[test]
    fn test_synthetic_voltage_range() {
        assert_eq!(synthetic_voltage_percent(0), 100);
        assert_eq!(synthetic_voltage_percent(100), 0);
        assert_eq!(synthetic_voltage_percent(101), 100);
        assert!((0..1000).all(|s| synthetic_voltage_percent(s) <= 100));
    }
}
