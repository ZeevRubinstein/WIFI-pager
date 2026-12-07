mod environment;
use environment::*;
use std::io::{self, BufRead, Write};
use esp_soc::{SocBus as _, Stop};
use esp_periph::AnalogSource;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() != 5 { return Err("usage: pager-cosim-bridge ROM FLASH ELF PRIVATE_DIR".into()); }
    let mac = [0x02,0x00,0x00,0x00,0x00,0x51];
    // Exact production module memory: N8, no PSRAM. No CPU/function stubs.
    let bus = esp32s3::bus::SocBus::new(8 << 20, 0, mac);
    let mut m = esp32s3::Machine::new(mac, bus);
    m.console.capture = true;
    m.console.mask = 0;
    m.load_rom(&std::fs::read(&args[1])?)?;
    m.write_flash(0, &std::fs::read(&args[2])?)?;
    m.add_symbols(&std::fs::read(&args[3])?)?;
    let env = attach(&mut m, &args[4])?;
    m.bus.periph.spi2.log = true; // Read-only observation through existing logger.
    m.boot_rom();
    println!("ready");
    io::stdout().flush()?;
    let mut seen_console = 0;
    for line in io::stdin().lock().lines() {
        let line = line?;
        let words: Vec<&str> = line.split_whitespace().collect();
        match words.first().copied() {
            Some("adc") => {
                let pin: u8 = words[1].parse()?;
                let volts: f32 = words[2].parse()?;
                if !(1..=20).contains(&pin) || !volts.is_finite() || !(0.0..=3.3).contains(&volts) {
                    return Err("invalid analog input".into());
                }
                m.bus.analog_set(pin, AnalogSource::Const(volts));
                println!("ok");
            }
            Some("gpio") => {
                m.bus.gpio_set_input(words[1].parse()?, words[2] == "1");
                println!("ok");
            }
            Some("run") => {
                let target_us: u64 = words[1].parse()?;
                m.max_cycles = target_us.checked_mul(240).ok_or("time overflow")?;
                if m.max_cycles < m.bus.cycles() { return Err("time cannot run backwards".into()); }
                let stop = m.run(u64::MAX);
                if !matches!(stop, Stop::Halted) { return Err(format!("unexpected stop: {stop:?}; {}", m.dump_regs()).into()); }
                let a1 = m.bus.adc_observation(1).ok_or("missing ADC1 pad")?;
                let a2 = m.bus.adc_observation(2).ok_or("missing ADC2 pad")?;
                let g = &m.bus.periph.gpio;
                println!("state {} {} {} {} {} {} {} {} {} {}", m.bus.cycles(), g.out, g.enable,
                    a1.raw, a1.generation, a2.raw, a2.generation, m.insns(), m.cores[0].insn_count, m.cores[1].insn_count);
                if m.console.uart0.len() > seen_console {
                    eprint!("{}", String::from_utf8_lossy(&m.console.uart0[seen_console..]));
                    seen_console = m.console.uart0.len();
                }
            }
            Some("spi") => {
                let spi = &m.bus.periph.spi2;
                println!("spi {} {} {} {} {} {} {} {} {} {} {}",
                    m.bus.cycles(), spi.transfers, spi.read(0x08), spi.read(0x0c),
                    spi.read(0x10), spi.read(0x14), spi.read(0x18), spi.read(0x1c),
                    spi.read(0x20), spi.read(0x30), spi.read(0xe8));
            }
            Some("inputs") => { println!("inputs {}",m.bus.periph.gpio.input); }
            Some("telemetry") => {
                let addr=m.sym_addr("_ZL14powerTelemetry").ok_or("no production telemetry symbol")?;
                let values=m.peek(addr,8);
                println!("telemetry {}", values.lines().map(|s| s.split_whitespace().nth(1).unwrap()).collect::<Vec<_>>().join(" "));
            }
            Some("activity") => { env.report(); }
            Some("link") => {
                let mut read_word = |symbol: &str| -> Result<String, Box<dyn std::error::Error>> {
                    let addr = m.sym_addr(symbol).ok_or("missing firmware link symbol")?;
                    let dump = m.peek(addr, 1);
                    Ok(dump.lines().next().ok_or("empty peek")?.split_whitespace().nth(1).ok_or("invalid peek")?.to_string())
                };
                let state = read_word("_ZL5state")?;
                let profile = read_word("_ZL7profile")?;
                let ap = m.bus.periph.wifi.link.ap().ok_or("no virtual AP")?;
                println!("link {} {} {:?}", state, profile, ap.wpa.state);
            }
            Some("network") => { println!("network {}", m.bus.periph.wifi.link.report().replace('\n', " | ")); }
            Some("power") => { env.power(words[1].parse()?); println!("ok"); }
            Some("frame") => { env.frame(words[1])?; println!("ok"); }
            Some("quit") => break,
            _ => return Err("unknown command".into()),
        }
        io::stdout().flush()?;
    }
    Ok(())
}
