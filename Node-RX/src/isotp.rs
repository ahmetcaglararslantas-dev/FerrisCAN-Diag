use bxcan::{Data, Frame, StandardId};
use rtt_target::rprintln;
use stm32f1xx_hal::{can::Can, pac, prelude::*, timer::SysDelay};

pub fn parse_single_frame(bytes: &[u8]) -> Option<&[u8]> {
    if bytes.len() < 2 {
        return None;
    }
    let pci_type = bytes[0] >> 4;
    let sf_len = (bytes[0] & 0x0F) as usize;
    if pci_type == 0 && sf_len > 0 && sf_len + 1 <= bytes.len() {
        Some(&bytes[1..=sf_len])
    } else {
        None
    }
}

pub fn send_single_frame(
    can: &mut bxcan::Can<Can<pac::CAN1>>,
    response_id: StandardId,
    data_slice: &[u8],
) -> bool {
    let res_data = Data::new(data_slice).unwrap();
    let res_frame = Frame::new_data(response_id, res_data);
    match nb::block!(can.transmit(&res_frame)) {
        Ok(_) => {
            rprintln!("ECU UDS Cevap -> {:02X?}", data_slice);
            true
        }
        Err(_) => {
            rprintln!("ECU Cevap Hatasi!");
            false
        }
    }
}

pub fn send_multi_frame(
    can: &mut bxcan::Can<Can<pac::CAN1>>,
    delay: &mut SysDelay,
    response_id: StandardId,
    payload: &[u8],
) {
    let mut ff = [0u8; 8];
    ff[0] = 0x10 | (((payload.len() >> 8) as u8) & 0x0F);
    ff[1] = (payload.len() & 0xFF) as u8;
    ff[2..8].copy_from_slice(&payload[0..6]);

    let ff_frame = Frame::new_data(response_id, Data::new(&ff).unwrap());
    if nb::block!(can.transmit(&ff_frame)).is_err() {
        rprintln!("ECU Multi-Frame FF gonderim hatasi!");
        return;
    }
    rprintln!("ECU Multi-Frame FF -> {:02X?}", ff);

    let mut fc_ok = false;
    let mut st_min: u32 = 10;

    for _ in 0..500 {
        if let Ok(fc_frame) = can.receive() {
            if let Some(fc_data) = fc_frame.data() {
                let fb: &[u8] = fc_data.as_ref();
                if fb.len() >= 3 && fb[0] == 0x30 {
                    st_min = fb[2] as u32;
                    rprintln!("ECU FC Alindi <- {:02X?} (STmin: {} ms)", fb, st_min);
                    fc_ok = true;
                    break;
                }
            }
        }
        delay.delay_ms(1_u32);
    }

    if !fc_ok {
        rprintln!("ECU Hata: Flow Control zaman asimi!");
        return;
    }

    let mut offset = 6;
    let mut seq: u8 = 1;

    while offset < payload.len() {
        if st_min > 0 {
            delay.delay_ms(st_min);
        }
        let end = (offset + 7).min(payload.len());
        let chunk = &payload[offset..end];

        let mut cf = [0u8; 8];
        cf[0] = 0x20 | (seq & 0x0F);
        cf[1..1 + chunk.len()].copy_from_slice(chunk);

        let cf_frame = Frame::new_data(response_id, Data::new(&cf[..1 + chunk.len()]).unwrap());
        let _ = nb::block!(can.transmit(&cf_frame));
        rprintln!("ECU Multi-Frame CF{} -> {:02X?}", seq, &cf[..1 + chunk.len()]);

        offset = end;
        seq = (seq + 1) & 0x0F;
    }
}