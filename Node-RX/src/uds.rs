use rtt_target::rprintln;

// UDS Servis ID'leri (SID)
const SID_SESSION_CTRL: u8 = 0x10;
const SID_ECU_RESET: u8 = 0x11;
const SID_CLEAR_DTC: u8 = 0x14;
const SID_READ_DTC: u8 = 0x19;
const SID_READ_DID: u8 = 0x22;
const SID_SECURITY_ACCESS: u8 = 0x27;
const SID_WRITE_DID: u8 = 0x2E;
const SID_TESTER_PRESENT: u8 = 0x3E;
const SID_NEGATIVE_RES: u8 = 0x7F;

// Negatif Yanit Kodlari (NRC)
const NRC_SERVICE_NOT_SUPPORTED: u8 = 0x11;
const NRC_SUBFUNCTION_NOT_SUPPORTED: u8 = 0x12;
const NRC_INCORRECT_LENGTH: u8 = 0x13;
const NRC_REQUEST_SEQUENCE_ERROR: u8 = 0x24;
const NRC_REQUEST_OUT_OF_RANGE: u8 = 0x31;
const NRC_SECURITY_ACCESS_DENIED: u8 = 0x33;
const NRC_INVALID_KEY: u8 = 0x35;
const NRC_SERVICE_NOT_SUPPORTED_IN_ACTIVE_SESSION: u8 = 0x7F;

const VIN: &[u8; 17] = b"TR1FERRISCAN20261";
const SECRET_MASK: u8 = 0x5A;

pub enum UdsResponse {
    Single([u8; 8], usize),
    Multi([u8; 20], usize),
    ResetAfter([u8; 8], usize),
}

pub struct EcuState {
    pub current_session: u8,
    pub security_unlocked: bool,
    seed_requested: bool,
    pub dtc_active: bool,
    pub max_speed_limit: u8,
    current_seed: [u8; 2],
}

impl EcuState {
    pub fn new() -> Self {
        Self {
            current_session: 0x01,
            security_unlocked: false,
            seed_requested: false,
            dtc_active: true,
            max_speed_limit: 180,
            current_seed: [0x12, 0x34],
        }
    }

    fn nrc(sid: u8, code: u8) -> UdsResponse {
        let mut buf = [0u8; 8];
        buf[..4].copy_from_slice(&[0x03, SID_NEGATIVE_RES, sid, code]);
        UdsResponse::Single(buf, 4)
    }

    pub fn handle_request(&mut self, uds_req: &[u8]) -> UdsResponse {
        let sid = uds_req[0];
        let mut res_buf = [0u8; 8];

        match sid {
            SID_SESSION_CTRL => {
                if uds_req.len() < 2 {
                    return Self::nrc(sid, NRC_INCORRECT_LENGTH);
                }
                let sub = uds_req[1];
                if sub == 0x01 || sub == 0x03 {
                    self.current_session = sub;
                    if self.current_session == 0x01 {
                        self.security_unlocked = false;
                        self.seed_requested = false;
                    }
                    res_buf[..3].copy_from_slice(&[0x02, sid + 0x40, self.current_session]);
                    UdsResponse::Single(res_buf, 3)
                } else {
                    Self::nrc(sid, NRC_SUBFUNCTION_NOT_SUPPORTED)
                }
            }
            SID_ECU_RESET => {
                if uds_req.len() < 2 {
                    return Self::nrc(sid, NRC_INCORRECT_LENGTH);
                }
                if uds_req[1] == 0x01 {
                    res_buf[..3].copy_from_slice(&[0x02, sid + 0x40, 0x01]);
                    UdsResponse::ResetAfter(res_buf, 3)
                } else {
                    Self::nrc(sid, NRC_SUBFUNCTION_NOT_SUPPORTED)
                }
            }
            SID_TESTER_PRESENT => {
                if uds_req.len() < 2 {
                    return Self::nrc(sid, NRC_INCORRECT_LENGTH);
                }
                if uds_req[1] == 0x00 {
                    res_buf[..3].copy_from_slice(&[0x02, sid + 0x40, 0x00]);
                    UdsResponse::Single(res_buf, 3)
                } else {
                    Self::nrc(sid, NRC_SUBFUNCTION_NOT_SUPPORTED)
                }
            }
            SID_READ_DTC => {
                if uds_req.len() < 3 {
                    return Self::nrc(sid, NRC_INCORRECT_LENGTH);
                }
                if uds_req[1] == 0x02 {
                    if self.dtc_active {
                        res_buf.copy_from_slice(&[0x07, sid + 0x40, 0x02, 0xFF, 0x02, 0x17, 0x00, 0x09]);
                        UdsResponse::Single(res_buf, 8)
                    } else {
                        res_buf[..4].copy_from_slice(&[0x03, sid + 0x40, 0x02, 0xFF]);
                        UdsResponse::Single(res_buf, 4)
                    }
                } else {
                    Self::nrc(sid, NRC_SUBFUNCTION_NOT_SUPPORTED)
                }
            }
            SID_CLEAR_DTC => {
                if !self.security_unlocked {
                    rprintln!("ECU: DTC silme reddedildi (Guvenlik kilidi KAPALI)!");
                    return Self::nrc(sid, NRC_SECURITY_ACCESS_DENIED);
                }
                if uds_req.len() < 4 {
                    return Self::nrc(sid, NRC_INCORRECT_LENGTH);
                }
                self.dtc_active = false;
                rprintln!("ECU: Tum ariza kodlari (DTC) SILINDI!");
                res_buf[..2].copy_from_slice(&[0x01, sid + 0x40]);
                UdsResponse::Single(res_buf, 2)
            }
            SID_SECURITY_ACCESS => {
                if self.current_session != 0x03 {
                    return Self::nrc(sid, NRC_SERVICE_NOT_SUPPORTED_IN_ACTIVE_SESSION);
                }
                if uds_req.len() < 2 {
                    return Self::nrc(sid, NRC_INCORRECT_LENGTH);
                }
                match uds_req[1] {
                    0x01 => {
                        if self.security_unlocked {
                            res_buf[..5].copy_from_slice(&[0x04, sid + 0x40, 0x01, 0x00, 0x00]);
                        } else {
                            self.seed_requested = true;
                            res_buf[..5].copy_from_slice(&[
                                0x04,
                                sid + 0x40,
                                0x01,
                                self.current_seed[0],
                                self.current_seed[1],
                            ]);
                        }
                        UdsResponse::Single(res_buf, 5)
                    }
                    0x02 => {
                        if !self.seed_requested {
                            return Self::nrc(sid, NRC_REQUEST_SEQUENCE_ERROR);
                        }
                        if uds_req.len() < 4 {
                            return Self::nrc(sid, NRC_INCORRECT_LENGTH);
                        }
                        let expected = [
                            self.current_seed[0] ^ SECRET_MASK,
                            self.current_seed[1] ^ SECRET_MASK,
                        ];
                        if uds_req[2] == expected[0] && uds_req[3] == expected[1] {
                            self.security_unlocked = true;
                            self.seed_requested = false;
                            rprintln!("ECU: Guvenlik kilidi ACILDI!");
                            res_buf[..3].copy_from_slice(&[0x02, sid + 0x40, 0x02]);
                            UdsResponse::Single(res_buf, 3)
                        } else {
                            self.seed_requested = false;
                            rprintln!("ECU: Yanlis Key! Kilit kapali kaldi.");
                            Self::nrc(sid, NRC_INVALID_KEY)
                        }
                    }
                    _ => Self::nrc(sid, NRC_SUBFUNCTION_NOT_SUPPORTED),
                }
            }
            SID_WRITE_DID => {
                if !self.security_unlocked {
                    rprintln!("ECU: DID yazma reddedildi (Guvenlik kilidi KAPALI)!");
                    return Self::nrc(sid, NRC_SECURITY_ACCESS_DENIED);
                }
                if uds_req.len() < 4 {
                    return Self::nrc(sid, NRC_INCORRECT_LENGTH);
                }
                let did = ((uds_req[1] as u16) << 8) | (uds_req[2] as u16);
                if did == 0xF101 {
                    self.max_speed_limit = uds_req[3];
                    rprintln!("ECU: Hiz limiti (0xF101) guncellendi -> {} km/h", self.max_speed_limit);
                    res_buf[..4].copy_from_slice(&[0x03, sid + 0x40, 0xF1, 0x01]);
                    UdsResponse::Single(res_buf, 4)
                } else {
                    Self::nrc(sid, NRC_REQUEST_OUT_OF_RANGE)
                }
            }
            SID_READ_DID => {
                if uds_req.len() < 3 {
                    return Self::nrc(sid, NRC_INCORRECT_LENGTH);
                }
                let did = ((uds_req[1] as u16) << 8) | (uds_req[2] as u16);
                match did {
                    0x010C => {
                        res_buf[..6].copy_from_slice(&[0x05, sid + 0x40, 0x01, 0x0C, 0x09, 0xC4]);
                        UdsResponse::Single(res_buf, 6)
                    }
                    0x0105 => {
                        res_buf[..5].copy_from_slice(&[0x04, sid + 0x40, 0x01, 0x05, 0x5A]);
                        UdsResponse::Single(res_buf, 5)
                    }
                    0xF101 => {
                        res_buf[..5].copy_from_slice(&[0x04, sid + 0x40, 0xF1, 0x01, self.max_speed_limit]);
                        UdsResponse::Single(res_buf, 5)
                    }
                    0xF190 => {
                        let mut payload = [0u8; 20];
                        payload[0] = sid + 0x40;
                        payload[1] = 0xF1;
                        payload[2] = 0x90;
                        payload[3..20].copy_from_slice(VIN);
                        UdsResponse::Multi(payload, 20)
                    }
                    _ => Self::nrc(sid, NRC_REQUEST_OUT_OF_RANGE),
                }
            }
            _ => Self::nrc(sid, NRC_SERVICE_NOT_SUPPORTED),
        }
    }

    pub fn on_timeout(&mut self) {
        if self.current_session != 0x01 {
            self.current_session = 0x01;
            self.security_unlocked = false;
            self.seed_requested = false;
            rprintln!("ECU [S3 TIMEOUT]: 5 sn hareketsizlik! Oturum Default (0x01) oldu, kilit KAPANDI.");
        }
    }
}