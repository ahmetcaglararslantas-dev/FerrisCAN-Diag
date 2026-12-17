#![no_std]
#![no_main]

use bxcan::{filter::Mask32, Data, Fifo, Frame, Id, StandardId};
use core::fmt::Write as _;
use cortex_m_rt::entry;
use panic_halt as _;
use rtt_target::{rprintln, rtt_init_print};
use stm32f1xx_hal::{
    can::Can,
    pac,
    prelude::*,
    serial::{Config, Serial},
};

#[entry]
fn main() -> ! {
    rtt_init_print!();
    rprintln!("FerrisCAN Node-TX (Seffaf UART <-> CAN Koprusu) baslatiliyor...");

    let dp = pac::Peripherals::take().unwrap();

    let mut flash = dp.FLASH.constrain();
    let rcc = dp.RCC.constrain();
    let clocks = rcc
        .cfgr
        .use_hse(8.MHz())
        .sysclk(72.MHz())
        .pclk1(36.MHz())
        .freeze(&mut flash.acr);

    let mut gpioa = dp.GPIOA.split();
    let mut gpioc = dp.GPIOC.split();
    let mut afio = dp.AFIO.constrain();

    let mut led = gpioc.pc13.into_push_pull_output(&mut gpioc.crh);

    // --- USART1 (PC <-> STM32) | PA9: TX, PA10: RX | 115200 baud ---
    let uart_tx_pin = gpioa.pa9.into_alternate_push_pull(&mut gpioa.crh);
    let uart_rx_pin = gpioa.pa10.into_floating_input(&mut gpioa.crh);

    let serial = Serial::new(
        dp.USART1,
        (uart_tx_pin, uart_rx_pin),
        &mut afio.mapr,
        Config::default().baudrate(115_200.bps()),
        &clocks,
    );
    let (mut uart_tx, mut uart_rx) = serial.split();

    // --- CAN1 (Node-TX <-> Node-RX) | PA12: TX, PA11: RX | 500 kbps ---
    let can_rx = gpioa.pa11.into_floating_input(&mut gpioa.crh);
    let can_tx = gpioa.pa12.into_alternate_push_pull(&mut gpioa.crh);

    let can_periph = Can::new(dp.CAN1, dp.USB);
    can_periph.assign_pins((can_tx, can_rx), &mut afio.mapr);

    let mut can = bxcan::Can::builder(can_periph)
        .set_bit_timing(0x0018_0005)
        .enable();

    // Tum CAN cercevelerini kabul et (0x7E8 UDS, OBD-II, Heartbeat vb.)
    can.modify_filters()
        .enable_bank(0, Fifo::Fifo0, Mask32::accept_all());

    let mut line_buf = [0u8; 64];
    let mut line_len: usize = 0;

    let _ = write!(uart_tx, "INFO:FerrisCAN Node-TX Koprusu Hazir\n");
    rprintln!("Seffaf CAN <-> UART Koprusu hazir (115200 baud, 500 kbps CAN).");

    loop {
        // 1. CAN hattindan gelen cerceveleri aninda PC'ye (UART) aktar
        if let Ok(frame) = can.receive() {
            if let Id::Standard(std_id) = frame.id() {
                led.toggle();
                let id_raw = std_id.as_raw();
                let _ = write!(uart_tx, "RX:{:03X}:", id_raw);
                if let Some(data) = frame.data() {
                    for &b in data.as_ref() {
                        let _ = write!(uart_tx, "{:02X}", b);
                    }
                }
                let _ = write!(uart_tx, "\n");
                rprintln!("CAN -> PC | RX:{:03X}", id_raw);
            }
        }

        // 2. PC'den (UART) gelen komutlari dinle ve CAN hattina bas
        if let Ok(byte) = uart_rx.read() {
            if byte == b'\r' {
                continue;
            }

            if byte == b'\n' {
                if line_len > 0 {
                    let cmd = &line_buf[..line_len];

                    if cmd == b"PING" {
                        let _ = write!(uart_tx, "PONG\n");
                    } else if cmd.len() > 3 && &cmd[..3] == b"TX:" {
                        match parse_tx_command(&cmd[3..]) {
                            Some((can_id, data_buf, data_len)) => {
                                if let Some(std_id) = StandardId::new(can_id) {
                                    if let Some(can_data) = Data::new(&data_buf[..data_len]) {
                                        let frame = Frame::new_data(std_id, can_data);
                                        if nb::block!(can.transmit(&frame)).is_ok() {
                                            led.toggle();
                                            rprintln!(
                                                "PC -> CAN | TX:{:03X} ({} byte)",
                                                can_id,
                                                data_len
                                            );
                                        } else {
                                            let _ = write!(uart_tx, "ERR:CAN_TX_FAIL\n");
                                        }
                                    } else {
                                        let _ = write!(uart_tx, "ERR:BAD_DATA\n");
                                    }
                                } else {
                                    let _ = write!(uart_tx, "ERR:BAD_ID\n");
                                }
                            }
                            None => {
                                let _ = write!(uart_tx, "ERR:BAD_FORMAT\n");
                            }
                        }
                    } else {
                        let _ = write!(uart_tx, "ERR:UNKNOWN_CMD\n");
                    }

                    line_len = 0;
                }
            } else if line_len < line_buf.len() {
                line_buf[line_len] = byte;
                line_len += 1;
            } else {
                line_len = 0;
            }
        }
    }
}

fn hex_val(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        b'A'..=b'F' => Some(b - b'A' + 10),
        _ => None,
    }
}

fn parse_u16_hex(bytes: &[u8]) -> Option<u16> {
    if bytes.is_empty() || bytes.len() > 4 {
        return None;
    }
    let mut val: u16 = 0;
    for &b in bytes {
        val = (val << 4) | (hex_val(b)? as u16);
    }
    Some(val)
}

fn parse_tx_command(rest: &[u8]) -> Option<(u16, [u8; 8], usize)> {
    let sep = rest.iter().position(|&b| b == b':')?;
    let id_bytes = &rest[..sep];
    let data_bytes = &rest[sep + 1..];

    let can_id = parse_u16_hex(id_bytes)?;
    if data_bytes.len() % 2 != 0 || data_bytes.len() / 2 > 8 {
        return None;
    }

    let mut out = [0u8; 8];
    let count = data_bytes.len() / 2;
    for i in 0..count {
        let hi = hex_val(data_bytes[2 * i])?;
        let lo = hex_val(data_bytes[2 * i + 1])?;
        out[i] = (hi << 4) | lo;
    }

    Some((can_id, out, count))
}