use std::{sync::{Arc,Mutex},io,net::{SocketAddrV4,Ipv4Addr},collections::VecDeque};
use esp_soc::{SocBus as _,board::{BoardModel,SpiPins},devices::DcsPanel,nat::{Nat,NatTransport,StdTransport,FlowId,Connect,Resolve},netcap::{NetCapture,NetTap},wifi::ApConfig};

struct LocalOnly { inner:StdTransport, answers:VecDeque<(u32,Resolve)>, next:u32 }
impl NatTransport for LocalOnly {
 fn tcp_connect(&mut self,d:SocketAddrV4)->Option<FlowId>{
  if d.ip().octets()!=[10,0,2,2] || d.port()!=18443 {return None;}
  self.inner.tcp_connect(SocketAddrV4::new(Ipv4Addr::LOCALHOST,18443))
 }
 fn tcp_state(&mut self,id:FlowId)->Connect{self.inner.tcp_state(id)}
 fn tcp_read(&mut self,id:FlowId,b:&mut[u8])->io::Result<usize>{self.inner.tcp_read(id,b)}
 fn tcp_write(&mut self,id:FlowId,b:&[u8])->io::Result<usize>{self.inner.tcp_write(id,b)}
 fn tcp_shutdown(&mut self,id:FlowId){self.inner.tcp_shutdown(id)}
 fn tcp_close(&mut self,id:FlowId,a:bool){self.inner.tcp_close(id,a)}
 fn udp_open(&mut self,_:SocketAddrV4)->io::Result<FlowId>{Err(io::ErrorKind::PermissionDenied.into())}
 fn udp_send(&mut self,_:FlowId,_:&[u8])->io::Result<usize>{Err(io::ErrorKind::PermissionDenied.into())}
 fn udp_recv(&mut self,_:FlowId,_:&mut[u8])->io::Result<usize>{Err(io::ErrorKind::WouldBlock.into())}
 fn udp_close(&mut self,_:FlowId){}
 fn resolver(&self)->[u8;4]{[10,0,2,3]}
 fn resolve(&mut self,name:&str,q:u16)->Option<u32>{
  self.next+=1;
  let r=if name=="time.cloudflare.com" || name=="pool.ntp.org" || name=="pager-active.test" {Resolve::Addrs(if q==1{vec![[10,0,2,2]]}else{vec![]},60)}else{Resolve::Failed(3)};
  self.answers.push_back((self.next,r));Some(self.next)
 }
 fn resolved(&mut self)->Option<(u32,Resolve)>{self.answers.pop_front()}
}

struct State { panel:DcsPanel, output:u64, enabled:u64, powered:bool, spi_bytes:u64, bad_routes:u64, edges:Vec<(u64,u8,bool)> }
struct PagerBoard(Arc<Mutex<State>>);
impl BoardModel for PagerBoard {
 fn name(&self)->&'static str{"actual-pager"}
 fn uses_spi_pins(&self)->bool{true}
 fn gpio_output_at(&mut self,cycle:u64,changes:&[(u8,bool)],enabled:u64,output:u64){
  let mut s=self.0.lock().unwrap();s.enabled=enabled;s.output=output;
  s.panel.dc=output&(1<<10)!=0;
  for &(pin,on) in changes {
   if [5,6,11,12,13].contains(&pin){s.edges.push((cycle,pin,on));}
   if pin==11 && !on{s.panel.reset();}
  }
 }
 fn spi_transfer_pins(&mut self,_host:u8,p:SpiPins,tx:&[u8],rx:usize)->Vec<u8>{
  let mut s=self.0.lock().unwrap();
  if p.sclk&(1<<36)==0 || p.mosi&(1<<35)==0 || p.cs&(1<<9)==0 {s.bad_routes+=1;return vec![255;rx];}
  if s.powered {for &b in tx{s.panel.byte(b);}s.spi_bytes+=tx.len() as u64;}
  vec![255;rx]
 }
}
pub struct Environment {state:Arc<Mutex<State>>,tap:NetTap}
impl Environment {
 pub fn report(&self){
  let mut s=self.state.lock().unwrap();let mut net=self.tap.lock().unwrap();
  let mut tx=0;let mut rx=0;
  for packet in net.take_live(){if packet[1]==0{tx+=1;}else{rx+=1;}}
  println!("activity {} {} {} {} {} {} {} {} {}",s.panel.pixels_written,s.spi_bytes,s.panel.sleeping as u8,s.panel.on as u8,s.bad_routes,tx,rx,s.panel.resets,
   s.edges.iter().map(|(t,p,v)|format!("{t}:{p}:{}",*v as u8)).collect::<Vec<_>>().join(","));
  s.edges.clear();
 }
 pub fn power(&self,volts:f64){let mut s=self.state.lock().unwrap();let good=(2.5..=3.0).contains(&volts);if good!=s.powered{s.panel.reset();}s.powered=good;}
 pub fn frame(&self,path:&str)->io::Result<()>{
  let s=self.state.lock().unwrap();let p=&s.panel;let mut bytes=Vec::with_capacity(153600);
  for y in 0..240 {for x in 0..320 {
   let (mut c,mut r)=if p.madctl&0x20!=0{(y,x)}else{(x,y)};
   if p.madctl&0x40!=0{c=239-c.min(239);}if p.madctl&0x80!=0{r=319-r.min(319);}
   let px=if c<240 && r<320{p.gram[r*240+c]}else{0};bytes.extend_from_slice(&px.to_le_bytes());
  }}
  std::fs::write(path,bytes)
 }
}
pub fn attach(m:&mut esp32s3::Machine,private:&str)->Result<Environment,Box<dyn std::error::Error>>{
 let state=Arc::new(Mutex::new(State{panel:DcsPanel::st7789(),output:0,enabled:0,powered:true,spi_bytes:0,bad_routes:0,edges:Vec::new()}));
 m.bus.board=Box::new(PagerBoard(state.clone()));m.bus.attach_board_devices();
 m.bus.spi2_timing=true;
 let ap=ApConfig::parse(std::fs::read_to_string(format!("{private}/ap.txt"))?.trim())?;
 m.bus.attach_wifi(ap,None)?;
 m.bus.attach_nat(Some(Nat::with_transport(false,Box::new(LocalOnly{inner:StdTransport::new(),answers:VecDeque::new(),next:0}))),true)?;
 let tap=Arc::new(Mutex::new(NetCapture::default()));
 {let mut n=tap.lock().unwrap();n.enable_live();n.set_pcap(Box::new(std::fs::File::create(format!("{private}/network.pcap"))?))?;}
 m.bus.set_net_tap(tap.clone())?;
 Ok(Environment{state,tap})
}
