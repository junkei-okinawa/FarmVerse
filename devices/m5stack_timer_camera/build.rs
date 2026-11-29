fn main() {
    // camera_stream の Wi-Fi 設定 (toml-cfg がコンパイル時に読む)
    println!("cargo:rerun-if-changed=cfg.toml");
    embuild::espidf::sysenv::output();
}
