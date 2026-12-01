/// バッテリー電圧計算ユーティリティ
/// ハードウェア非依存の純粋関数を提供

/// ADCピンで測定した電圧(mV, 分圧後)を分圧比から実際のバッテリー電圧(mV)に変換する
///
/// # Arguments
/// - `adc_mv`: ADCピンで測定された電圧 (mV, 分圧後)
/// - `divider_ratio`: 分圧比の逆数。例えば R_top:R_bottom = 100kΩ:100kΩ の
///   1:1分圧（バッテリー電圧の半分がADCピンにかかる）なら 2.0 を指定する。
pub fn adc_mv_to_battery_mv(adc_mv: f32, divider_ratio: f32) -> f32 {
    adc_mv * divider_ratio
}

/// 電圧(mV)をパーセンテージ(0-100)に変換する
///
/// # Arguments
/// - `voltage_mv`: バッテリー電圧 (mV)
/// - `min_mv`: 最小電圧（0%相当、放電カットオフ電圧）
/// - `max_mv`: 最大電圧（100%相当、満充電電圧）
pub fn calculate_voltage_percentage(voltage_mv: f32, min_mv: f32, max_mv: f32) -> u8 {
    let range_mv = max_mv - min_mv;

    let percentage = if range_mv <= 0.0 {
        0.0
    } else {
        ((voltage_mv - min_mv) / range_mv * 100.0)
            .max(0.0)
            .min(100.0)
    };

    percentage.round() as u8
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_adc_mv_to_battery_mv_ratio_2() {
        // 100kΩ:100kΩ の1:1分圧 (ratio=2.0): ADC 2100mV -> バッテリー 4200mV
        assert_eq!(adc_mv_to_battery_mv(2100.0, 2.0), 4200.0);
    }

    #[test]
    fn test_adc_mv_to_battery_mv_ratio_1() {
        // 分圧なし (ratio=1.0)
        assert_eq!(adc_mv_to_battery_mv(3000.0, 1.0), 3000.0);
    }

    #[test]
    fn test_voltage_percentage_full() {
        assert_eq!(calculate_voltage_percentage(4200.0, 3000.0, 4200.0), 100);
    }

    #[test]
    fn test_voltage_percentage_empty() {
        assert_eq!(calculate_voltage_percentage(3000.0, 3000.0, 4200.0), 0);
    }

    #[test]
    fn test_voltage_percentage_mid() {
        // 3600mV -> 50%
        assert_eq!(calculate_voltage_percentage(3600.0, 3000.0, 4200.0), 50);
    }

    #[test]
    fn test_voltage_percentage_clamped_above_max() {
        assert_eq!(calculate_voltage_percentage(4500.0, 3000.0, 4200.0), 100);
    }

    #[test]
    fn test_voltage_percentage_clamped_below_min() {
        assert_eq!(calculate_voltage_percentage(2000.0, 3000.0, 4200.0), 0);
    }

    #[test]
    fn test_voltage_percentage_invalid_range() {
        assert_eq!(calculate_voltage_percentage(3500.0, 4200.0, 3000.0), 0);
    }
}
