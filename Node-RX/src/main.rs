#![no_std]
#![no_main]

mod isotp;
mod uds;

use bxcan::{filter::Mask32, Fifo, StandardId};
use cortex_m_rt::entry;
use panic_halt as _;
use rtt_target::{rprintln, rtt_init_print};
use stm32f1xx_hal::{can::Can, pac, prelude::*};
use uds::{EcuState, UdsResponse};

const REQ_ID: u16 = 0x7E0; // Tester -> ECU
const RES_ID: u16 = 0x7E8; // ECU -> Tester
const S3_TIMEOUT_MS: u32 = 5000; // 5 saniye oturum zaman asimi

#[entry]
fn main() -> ! {
    rtt_init_print!();
    rprintln!("UDS ECU (Node-RX - Moduler + S3 Timeout) baslatiliyor...");

    let cp = pac::CorePeripherals::take().unwrap();
    let dp = pac::Peripherals::take().unwrap();

    let mut flash = dp.FLASH.constrain();
    let rcc = dp.RCC.constrain();
    let clocks = rcc
        .cfgr
        .use_hse(8.MHz())
        .sysclk(72.MHz())
        .pclk1(36.MHz())
        .freeze(&mut flash.acr);

    let mut delay = cp.SYST.delay(&clocks);

    let mut gpioa = dp.GPIOA.split();
    let mut gpioc = dp.GPIOC.split();
    let mut afio = dp.AFIO.constrain();

    let mut led = gpioc.pc13.into_push_pull_output(&mut gpioc.crh);

    let rx = gpioa.pa11.into_floating_input(&mut gpioa.crh);
    let tx = gpioa.pa12.into_alternate_push_pull(&mut gpioa.crh);

    let can_periph = Can::new(dp.CAN1, dp.USB);
    can_periph.assign_pins((tx, rx), &mut afio.mapr);

    // 36 MHz PCLK1 icin 500 kbps
    let mut can = bxcan::Can::builder(can_periph)
        .set_bit_timing(0x0018_0005)
        .enable();

    let filter_id = StandardId::new(REQ_ID).unwrap();
    can.modify_filters().enable_bank(
        0,
        Fifo::Fifo0,
        Mask32::frames_with_std_id(filter_id, StandardId::MAX),
    );

    let response_id = StandardId::new(RES_ID).unwrap();
    let mut ecu = EcuState::new();
    let mut idle_ms: u32 = 0;

    rprintln!(
        "UDS ECU hazir (Oturum: 0x{:02X}, Kilit: {}, DTC: {}, Hiz Limiti: {} km/h).",
        ecu.current_session,
        if ecu.security_unlocked { "ACIK" } else { "KAPALI" },
        if ecu.dtc_active { "P0217 AKTIF" } else { "TEMIZ" },
        ecu.max_speed_limit
    );

    loop {
        if let Ok(frame) = can.receive() {
            led.toggle();
            idle_ms = 0; // Istek geldigi icin S3 sayacini sifirla

            if let Some(data) = frame.data() {
                if let Some(uds_req) = isotp::parse_single_frame(data.as_ref()) {
                    rprintln!("ECU UDS Istek <- SID: 0x{:02X} | Veri: {:02X?}", uds_req[0], uds_req);

                    match ecu.handle_request(uds_req) {
                        UdsResponse::Single(buf, len) => {
                            isotp::send_single_frame(&mut can, response_id, &buf[..len]);
                        }
                        UdsResponse::Multi(payload, len) => {
                            isotp::send_multi_frame(&mut can, &mut delay, response_id, &payload[..len]);
                        }
                        UdsResponse::ResetAfter(buf, len) => {
                            if isotp::send_single_frame(&mut can, response_id, &buf[..len]) {
                                rprintln!("ECU: Yazilimsal Reset (0x11) uygulanıyor...");
                                delay.delay_ms(20_u32);
                                pac::SCB::sys_reset();
                            }
                        }
                    }
                }
            }
        } else {
            delay.delay_ms(1_u32);
            if ecu.current_session != 0x01 {
                idle_ms += 1;
                if idle_ms >= S3_TIMEOUT_MS {
                    ecu.on_timeout();
                    idle_ms = 0;
                }
            }
        }
    }
}