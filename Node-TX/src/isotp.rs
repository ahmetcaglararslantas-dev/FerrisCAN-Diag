use bxcan::{Data, Frame, StandardId};
use rtt_target::rprintln;
use stm32f1xx_hal::{can::Can, pac, prelude::*, timer::SysDelay};

pub fn transceive(
    can: &mut bxcan::Can<Can<pac::CAN1>>,
    delay: &mut SysDelay,
    req_id: StandardId,
    uds_req: &[u8],
    out_buf: &mut [u8; 64],
) -> Option<usize> {
    // ISO-TP Single Frame paketle: [Uzunluk, UDS Veri...]
    let mut sf = [0u8; 8];
    sf[0] = uds_req.len() as u8;
    sf[1..1 + uds_req.len()].copy_from_slice(uds_req);

    let frame = Frame::new_data(req_id, Data::new(&sf[..1 + uds_req.len()]).unwrap());
    if nb::block!(can.transmit(&frame)).is_err() {
        rprintln!("Gonderim Hatasi!");
        return None;
    }

    for _ in 0..500 {
        if let Ok(res_frame) = can.receive() {
            if let Some(res_data) = res_frame.data() {
                let b: &[u8] = res_data.as_ref();
                if b.len() < 2 {
                    return None;
                }
                let pci_type = b[0] >> 4;

                if pci_type == 0 {
                    // --- SINGLE FRAME ---
                    rprintln!("Ham Cevap (SF) <- {:02X?}", b);
                    let sf_len = (b[0] & 0x0F) as usize;
                    if sf_len + 1 <= b.len() {
                        out_buf[..sf_len].copy_from_slice(&b[1..=sf_len]);
                        return Some(sf_len);
                    }
                    return None;
                } else if pci_type == 1 && b.len() >= 8 {
                    // --- FIRST FRAME (MULTI-FRAME) ---
                    let total_len = (((b[0] & 0x0F) as usize) << 8) | (b[1] as usize);
                    rprintln!("Multi-Frame FF <- Toplam: {} byte | {:02X?}", total_len, b);

                    let mut offset = 6.min(total_len);
                    out_buf[..offset].copy_from_slice(&b[2..2 + offset]);

                    // Flow Control (FC) gonder
                    let fc_frame = Frame::new_data(req_id, Data::new(&[0x30, 0x00, 0x0A]).unwrap());
                    let _ = nb::block!(can.transmit(&fc_frame));
                    rprintln!("Flow Control -> [30, 00, 0A]");

                    let mut expected_seq: u8 = 1;
                    let mut cf_timeout = 0;

                    while offset < total_len && cf_timeout < 500 {
                        if let Ok(cf_frame) = can.receive() {
                            if let Some(cf_data) = cf_frame.data() {
                                let cb: &[u8] = cf_data.as_ref();
                                if !cb.is_empty() && (cb[0] >> 4) == 2 {
                                    let seq = cb[0] & 0x0F;
                                    if seq == expected_seq {
                                        let rem = total_len - offset;
                                        let take = rem.min(cb.len() - 1);
                                        out_buf[offset..offset + take]
                                            .copy_from_slice(&cb[1..1 + take]);
                                        offset += take;
                                        expected_seq = (expected_seq + 1) & 0x0F;
                                        cf_timeout = 0;
                                        rprintln!("Multi-Frame CF{} <- {:02X?}", seq, cb);
                                    }
                                }
                            }
                        } else {
                            delay.delay_ms(1_u32);
                            cf_timeout += 1;
                        }
                    }

                    if offset == total_len {
                        return Some(total_len);
                    } else {
                        rprintln!("  [HATA] Multi-Frame eksik kaldi ({}/{})", offset, total_len);
                        return None;
                    }
                }
            }
            return None;
        }
        delay.delay_ms(1_u32);
    }

    rprintln!("  [HATA] Zaman asimi! ECU cevap vermedi.");
    None
}