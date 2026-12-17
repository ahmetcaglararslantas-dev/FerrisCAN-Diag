use rtt_target::rprintln;

const SECRET_MASK: u8 = 0x5A;

pub struct TesterState {
    step: u8,
    last_seed: [u8; 2],
}

impl TesterState {
    pub fn new() -> Self {
        Self {
            step: 0,
            last_seed: [0x00, 0x00],
        }
    }

    pub fn build_request(&self, buf: &mut [u8; 7]) -> (&'static str, usize) {
        match self.step {
            0 => {
                buf[..2].copy_from_slice(&[0x3E, 0x00]);
                ("Tester Present (0x3E 0x00)", 2)
            }
            1 => {
                buf[..2].copy_from_slice(&[0x10, 0x03]);
                ("Session Control (Extended)", 2)
            }
            2 => {
                buf[..3].copy_from_slice(&[0x22, 0xF1, 0x01]);
                ("Hiz Limiti Oku (0xF101 - Varsayilan)", 3)
            }
            3 => {
                buf[..4].copy_from_slice(&[0x2E, 0xF1, 0x01, 210]);
                ("Hiz Limiti Yaz 210 km/h (Kilit Kapali - NRC 0x33)", 4)
            }
            4 => {
                buf[..2].copy_from_slice(&[0x27, 0x01]);
                ("Security Access - Seed Iste", 2)
            }
            5 => {
                let k0 = self.last_seed[0] ^ SECRET_MASK;
                let k1 = self.last_seed[1] ^ SECRET_MASK;
                buf[..4].copy_from_slice(&[0x27, 0x02, k0, k1]);
                ("Security Access - Dogru Key Gonder", 4)
            }
            6 => {
                buf[..4].copy_from_slice(&[0x2E, 0xF1, 0x01, 210]);
                ("Hiz Limiti Yaz 210 km/h (Kilit Acik - 0x6E)", 4)
            }
            7 => {
                buf[..3].copy_from_slice(&[0x22, 0xF1, 0x01]);
                ("Hiz Limiti Oku (0xF101 - Dogrulama)", 3)
            }
            8 => {
                buf[..3].copy_from_slice(&[0x19, 0x02, 0xFF]);
                ("DTC Oku (0x19 0x02)", 3)
            }
            9 => {
                buf[..4].copy_from_slice(&[0x14, 0xFF, 0xFF, 0xFF]);
                ("DTC Sil (0x14)", 4)
            }
            10 => {
                buf[..3].copy_from_slice(&[0x22, 0xF1, 0x90]);
                ("VIN Oku - Multi-Frame (0xF190)", 3)
            }
            _ => {
                buf[..2].copy_from_slice(&[0x11, 0x01]);
                ("ECU Reset - Hard Reset (0x11 0x01)", 2)
            }
        }
    }

    pub fn handle_response(&mut self, uds: &[u8]) {
        if uds.is_empty() {
            return;
        }
        match uds[0] {
            0x50 if uds.len() >= 2 => {
                rprintln!("  [OK] Oturum degisti: 0x{:02X}", uds[1]);
            }
            0x51 if uds.len() >= 2 => {
                rprintln!("  [OK] ECU Hard Reset onaylandi! (Yeniden basliyor...)");
            }
            0x54 => {
                rprintln!("  [OK] Tum ariza kodlari (DTC) SILINDI!");
            }
            0x59 if uds.len() >= 3 => {
                if uds.len() >= 7 {
                    rprintln!(
                        "  [DTC] Aktif Ariza: P{:02X}{:02X} (Durum: 0x{:02X})",
                        uds[3],
                        uds[4],
                        uds[6]
                    );
                } else {
                    rprintln!("  [OK] Kayitli ariza kodu YOK (Temiz).");
                }
            }
            0x62 if uds.len() >= 4 => {
                let did = ((uds[1] as u16) << 8) | (uds[2] as u16);
                match did {
                    0xF101 => {
                        rprintln!("  [OK] Hiz Limiti (0xF101): {} km/h", uds[3]);
                    }
                    0xF190 => {
                        if let Ok(vin_str) = core::str::from_utf8(&uds[3..]) {
                            rprintln!("  [OK] VIN (Sasi No): {}", vin_str);
                        }
                    }
                    _ => {
                        rprintln!("  [OK] DID 0x{:04X} okundu: {:02X?}", did, &uds[3..]);
                    }
                }
            }
            0x67 if uds.len() >= 2 => {
                if uds[1] == 0x01 && uds.len() >= 4 {
                    self.last_seed = [uds[2], uds[3]];
                    rprintln!("  [OK] Seed alindi: {:02X?}", self.last_seed);
                } else if uds[1] == 0x02 {
                    rprintln!("  [OK] Guvenlik kilidi ACILDI!");
                }
            }
            0x6E if uds.len() >= 3 => {
                let did = ((uds[1] as u16) << 8) | (uds[2] as u16);
                rprintln!("  [OK] DID 0x{:04X} basariyla yazildi!", did);
            }
            0x7E => {
                rprintln!("  [OK] Tester Present onaylandi (Hat canli).");
            }
            0x7F if uds.len() >= 3 => {
                rprintln!(
                    "  [NRC] Negatif Yanit -> SID: 0x{:02X}, Hata Kodu: 0x{:02X}",
                    uds[1],
                    uds[2]
                );
            }
            _ => {
                rprintln!("  [?] Bilinmeyen UDS yaniti: {:02X?}", uds);
            }
        }
    }

    pub fn advance(&mut self) {
        self.step = (self.step + 1) % 12;
    }
}