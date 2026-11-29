# INA226 による Timer Camera のバッテリー電流測定

Timer Camera をバッテリー (14500 リチウムイオン電池) だけで動かし、その電流を INA226 で測るための配線です。
INA226 の読み取りは、既存の `devices/ina226_power_monitor` (XIAO ESP32S3) を使います。

根拠:

- Timer Camera 回路図 `Sch_M5TimerCAM.pdf` (https://m5stack-doc.oss-cn-shenzhen.aliyuncs.com/1042/Sch_M5TimerCAM.pdf)
- `devices/ina226_power_monitor/README.md` の配線 (I2C, 1kΩ 保護抵抗, VBUS)

## 回路図

```mermaid
graph LR
    subgraph BAT["電池ボックス (14500 Li-ion, 3.0〜4.2V)"]
        B_P["＋"]
        B_N["－"]
    end

    subgraph INA["INA226 モジュール (シャント 0.1Ω)"]
        I_INP["IN+ (V-IN+)"]
        I_INM["IN- (V-IN-)"]
        I_VBS["VBUS / VBS"]
        I_VCC["VCC"]
        I_GND["GND"]
        I_SDA["SDA"]
        I_SCL["SCL"]
    end

    subgraph TC["Timer Camera J4 (バッテリーコネクタ)"]
        J_VBAT["PIN2 = VBAT_IN"]
        J_GND["PIN1 = GND"]
    end

    subgraph XIAO["XIAO ESP32S3 (ina226_power_monitor)"]
        X_3V3["3V3"]
        X_GND["GND"]
        X_D4["D4 = GPIO5 (SDA)"]
        X_D5["D5 = GPIO6 (SCL)"]
        X_USB["USB-C → Mac"]
    end

    R1["1kΩ"]
    R2["1kΩ"]

    B_P -->|電流の向き| I_INP
    I_INM --> J_VBAT
    I_INM --- I_VBS
    B_N --- J_GND
    B_N --- X_GND
    X_GND --- I_GND
    X_3V3 --- I_VCC
    X_D4 --- R1 --- I_SDA
    X_D5 --- R2 --- I_SCL
```

ターミナルで見る場合:

```text
 電池ボックス                INA226                     Timer Camera J4
 (14500 Li-ion)          ┌───────────┐
   ＋ ──────────────────▶│ IN+       │
                         │       IN- ├──┬────────────▶ PIN2 (VBAT_IN)
                         │      VBUS ├──┘
                         │       VCC ├──────── XIAO 3V3
                         │       SDA ├──[1kΩ]─ XIAO D4 (GPIO5)
                         │       SCL ├──[1kΩ]─ XIAO D5 (GPIO6)
                         │       GND ├──┐
                         └───────────┘  │
   － ──────────────────────────────────┼────────────▶ PIN1 (GND)
                                        └──── XIAO GND

 XIAO の USB-C ──▶ Mac (XIAO の電源とシリアル出力)
 Timer Camera の USB-C ──▶ 測定中は「何もつながない」
```

## 壊さないための注意

### 1. 測定中は Timer Camera の USB を抜く (最重要)

Timer Camera は USB の 5V から TP4057 で電池を充電します (回路図 U11)。
USB をつないだまま電池をつなぐと、次の問題が起きます。

- 充電電流が INA226 を逆向きに流れ、測定値がマイナスになる
- USB からも給電されるため、G33 を LOW にしても電源が切れない。電源オフの測定にならない
- Mac の GND と電池の GND が 2 経路でつながる

ファームの書き込みは USB で行い、書き込み後に **USB を抜いてから** 電池をつなぎます。

### 2. 電池の極性と電圧を先に測る

- テスターで電池ボックスの出力を測り、3.0〜4.2V であることと ＋/－ の向きを確認する
- 14500 には LiFePO4 (3.2V) や 1.5V の乾電池型もある。3.7V 系のリチウムイオン電池であること
- 電池ボックスにはヒューズがない。配線中は電池を抜いておく。ショートすると数 A 流れる

### 3. J4 のどちらが GND かを導通で確認する

回路図では J4 の PIN1 = GND、PIN2 = VBAT_IN です。ただし基板上のどちらが PIN1 かは、実物で確認します。

- Timer Camera の電源が入っていない状態 (USB も電池も外す) で、テスターを導通モードにする
- J4 の 2 ピンのうち、USB-C コネクタの金属シェルと導通する方が GND (PIN1)
- もう一方が VBAT_IN (PIN2)。ここに INA226 の IN- をつなぐ
- 逆につなぐと、逆電圧の保護回路は回路図に見当たらないので壊れる可能性が高い

### 4. コネクタの形状

公式ドキュメントでは J4 は SH1.0-2P と書かれていますが、回路図の部品名は `SMT_HDR_2x1.25mm` です。
電池ボックス側のプラグが合わないときは、無理に挿さないでください。

### 5. INA226 の測定範囲

- シャント 0.1Ω で、測れるのは最大約 819mA (シャント電圧の上限 81.92mV)。今回のテストは Wi-Fi を使わないので十分収まる
- 分解能は約 25µA/カウント。公称 2µA の電源オフ状態は「ほぼ 0」としか読めない
- VBUS は IN- (Timer Camera 側) につなぐ。電池の電圧ではなく Timer Camera に届いている電圧を測る

## つなぐ順番

1. 電池を電池ボックスから抜いた状態で、上記 2・3 を確認する
2. Timer Camera に USB で `power_test` を書き込み、**USB を抜く**
3. XIAO・INA226・Timer Camera J4・電池ボックスを配線する (電池はまだ入れない)
4. XIAO を Mac につなぎ、INA226 が 0mA 付近を示すことを確認する
5. 電池を電池ボックスに入れる。Timer Camera は PWR ボタンを 2 秒長押しすると起動する
6. INA226 の値が、テストの各段階 (動作中・スタンバイ・スリープ・電源オフ) で変わることを記録する
7. 終わったら、まず電池を抜いてから配線を外す
