import {JSDOM,VirtualConsole} from 'jsdom';
import fs from 'node:fs';
import assert from 'node:assert/strict';
const frontendRoot=new URL('../',import.meta.url);
import {mountApplication} from '../assets/src/application.js';
const result={id:7,status:'DONE',cloudinaryUrl:'https://example.com/original.png',annotatedUrl:'https://example.com/annotated.png',createdAt:'2026-10-31T06:00:00Z',count:1,confidenceAvg:.93,requiresConfirmation:true,detections:[{id:9,label:'plastic',labelDisplay:'Chai nhựa',confidence:.93,status:'NEEDS_CONFIRM',binName:'Thu gom nhựa',action:'Làm sạch trước khi thu gom.'}]};
const summary={id:7,accountId:1,fullName:'Người kiểm thử',phone:'0912345678',createdAt:result.createdAt,imageUrl:result.cloudinaryUrl,status:'DONE',count:1,confidenceAvg:.93,materials:['plastic'],requiresConfirmation:true};
const pageResult=items=>({items,total:items.length,page:0,size:12,totalPages:1});
const statistics={totalScans:1,totalUsers:2,activeUsers:1,failedScans:0,completedScans:1,totalObjects:1,confidenceAvg:.93,needsConfirmation:1,from:'2026-10-01',to:'2026-10-31',materials:[{label:'plastic',count:1}],daily:[{label:'2026-10-30',count:0},{label:'2026-10-31',count:1}]};
async function waitFor(test){for(let i=0;i<50;i++){if(test())return;await new Promise(r=>setTimeout(r,5));}throw Error('Timed out waiting for frontend state');}
async function app(page,area='user',routes={},authenticated=true,query='') {
 const errors=[],calls=[];const console=new VirtualConsole();console.on('jsdomError',e=>{if(!e.message.includes('navigation'))errors.push(e.message);});
 const dom=new JSDOM(`<body data-page="${page}" data-area="${area}"><div id="app"></div></body>`,{url:`http://127.0.0.1:5173/${area==='admin'?'Admin':'User'}/test.html${query}`,runScripts:'outside-only',virtualConsole:console});
 const w=dom.window;w.Headers=Headers;w.AbortSignal=AbortSignal;w.TRASHSMART_CONFIG={apiBase:'http://127.0.0.1:8080'};
 w.HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','');};w.HTMLDialogElement.prototype.close=function(){this.removeAttribute('open');this.dispatchEvent(new w.Event('close'));};
 w.URL.createObjectURL=()=> 'blob:http://127.0.0.1/fixture';w.URL.revokeObjectURL=()=>{};
 w.Image=class {width=200;height=200;async decode(){}};
 if(authenticated)w.sessionStorage.setItem(`trashsmart.${area}.session`,JSON.stringify({token:'test-token',account:{role:area==='admin'?'ADMIN':'USER'}}));
 w.fetch=async(url,opts)=>{
   const path=url.replace('http://127.0.0.1:8080/api/v1','');calls.push({path,opts});
   const key=Object.keys(routes).find(key=>path===key || key.endsWith('*')&&path.startsWith(key.slice(0,-1)));
   let value=key?routes[key]:path==='/system/info'?{application:'TrashSmart',scanApiVersion:1,adminProfileApiVersion:1}:path==='/auth/me'?{data:{id:1,fullName:'Người kiểm thử',phone:'0912345678',role:area==='admin'?'ADMIN':'USER'}}:path.startsWith('/admin/statistics')?statistics:path.startsWith('/admin/scans')?pageResult([summary]):path.startsWith('/scans?')?pageResult([summary]):path.startsWith('/scans/')?result:{};
   if(typeof value==='function')value=await value(path,opts);
   if(value instanceof Error)throw value;
   return {ok:!value.__status||value.__status<400,status:value.__status||200,json:async()=>value};
 };
 mountApplication(w);await waitFor(()=>w.document.querySelector('main:not(:has(>.loading)),.notice.error') || !authenticated && calls.length);
 return {dom,w,d:w.document,calls,errors,close(){assert.deepEqual(errors,[]);w.close();}};
}
const tests=[];
async function test(name,fn){await fn();tests.push(name);console.log('PASS',name);}
await test('Hai trang User và Admin giữ riêng trạng thái và trình xử lý khi cùng mở',async()=>{
 const [user,admin]=await Promise.all([
  app('history','user',{'/auth/me':{fullName:'User riêng',role:'USER'}}),
  app('home','admin',{'/auth/me':{fullName:'Admin riêng',role:'ADMIN'}})
 ]);
 await waitFor(()=>user.d.querySelector('.scan-card')&&admin.d.querySelector('.stats'));
 assert.equal(user.d.querySelector('.account-name').textContent,'User riêng');
 assert.equal(admin.d.querySelector('.account-name').textContent,'Admin riêng');
 user.d.querySelector('#material').value='plastic';
 user.d.querySelector('#filters').dispatchEvent(new user.w.Event('submit',{cancelable:true}));
 await waitFor(()=>user.calls.some(c=>c.path.includes('material=plastic')));
 assert(!admin.calls.some(c=>c.path.includes('material=plastic')));
 assert(admin.d.querySelector('.sidebar'));
 user.close();admin.close();
});
await test('Trang chủ dùng thương hiệu chung và kiểm tra ảnh trước khi gửi',async()=>{
 const a=await app('home','user',{},false);assert.match(a.d.querySelector('h1').textContent,/Phân loại đúng/);assert.equal(a.d.querySelector('.brand img').getAttribute('src'),'../assets/logo.svg');a.d.querySelector('#scan').click();assert.match(a.d.querySelector('#upload-error').textContent,/chọn hoặc chụp/);a.close();
});
await test('Tải ảnh gửi đúng multipart qua BE',async()=>{
 const a=await app('home','user',{'/scans':result});const input=a.d.querySelector('#file');Object.defineProperty(input,'files',{value:[new a.w.File(['image'],'chai.png',{type:'image/png'})]});input.dispatchEvent(new a.w.Event('change'));await waitFor(()=>a.d.querySelector('.preview'));a.d.querySelector('#scan').click();await waitFor(()=>a.calls.some(c=>c.path==='/scans')&&!a.d.querySelector('#scan').disabled);const upload=a.calls.find(c=>c.path==='/scans');assert.equal(upload.opts.method,'POST');assert.equal(upload.opts.body.get('file').name,'chai.png');assert.equal(upload.opts.headers.get('Authorization'),'Bearer test-token');a.close();
});
await test('Kết quả giữ trạng thái cần xác nhận và đổi ảnh gốc/nhận diện',async()=>{
 const a=await app('result','user',{},true,'?id=7');await waitFor(()=>a.d.querySelector('.detection'));assert.match(a.d.querySelector('#result').textContent,/Cần kiểm tra thêm/);assert.match(a.d.querySelector('.detection').textContent,/93%/);const buttons=a.d.querySelectorAll('[data-image]');buttons[1].click();assert.equal(a.d.querySelector('[data-result-image]').src,result.cloudinaryUrl);a.close();
});
await test('Kết quả rỗng có hướng dẫn chụp lại',async()=>{
 const a=await app('result','user',{'/scans/7':{...result,count:0,detections:[]}},true,'?id=7');await waitFor(()=>a.d.querySelector('.empty h2'));assert.match(a.d.querySelector('.empty').textContent,/Chưa tìm thấy rác/);a.close();
});
await test('Lượt quét lỗi có thể thử lại cùng ID',async()=>{
 let retry=false;const a=await app('result','user',{'/scans/7':()=>retry?result:{...result,status:'ERROR',errorMessage:'AI đang bận'},'/scans/7/retry':()=>{retry=true;return result;}},true,'?id=7');await waitFor(()=>a.d.querySelector('[data-retry]'));a.d.querySelector('[data-retry]').click();await waitFor(()=>a.d.querySelector('.detection'));assert(a.calls.some(c=>c.path==='/scans/7/retry'&&c.opts.method==='POST'));a.close();
});
await test('Lịch sử gửi bộ lọc vật liệu và chặn khoảng ngày sai',async()=>{
 const a=await app('history');await waitFor(()=>a.d.querySelector('.scan-card'));a.d.querySelector('#material').value='plastic';a.d.querySelector('#filters').dispatchEvent(new a.w.Event('submit',{cancelable:true}));await waitFor(()=>a.calls.some(c=>c.path.includes('material=plastic')));a.d.querySelector('#from').value='2026-10-31';a.d.querySelector('#to').value='2026-10-01';a.d.querySelector('#filters').dispatchEvent(new a.w.Event('submit',{cancelable:true}));assert.match(a.d.querySelector('#filter-error').textContent,/Ngày bắt đầu/);a.close();
});
await test('Dashboard admin hiển thị dữ liệu API và bốn mục điều hướng',async()=>{
 const a=await app('home','admin');await waitFor(()=>a.d.querySelector('.stats'));assert.equal(a.d.querySelectorAll('.sidebar .nav a').length,6);assert.equal(a.d.querySelectorAll('.stat').length,4);assert(a.d.querySelector('svg.chart'));assert.match(a.d.querySelector('main').textContent,/Không phải độ chính xác/);a.close();
});
await test('Admin mở chi tiết lượt quét trong hộp thoại',async()=>{
 const a=await app('history','admin');await waitFor(()=>a.d.querySelector('[data-detail]'));a.d.querySelector('[data-detail]').click();await waitFor(()=>a.d.querySelector('#detail-dialog .detection'));assert(a.d.querySelector('dialog').hasAttribute('open'));a.close();
});
await test('Admin thống kê dùng cùng layout và bộ lọc ngày',async()=>{
 const a=await app('statistics','admin');await waitFor(()=>a.d.querySelector('.stats'));assert(a.d.querySelector('#filters'));assert.match(a.d.querySelector('main').textContent,/Trạng thái xử lý/);a.close();
});
await test('Admin cập nhật và khóa tài khoản bằng API',async()=>{
 const user={id:1,fullName:'Người kiểm thử',phone:'0912345678',email:'test@example.com',active:true,createdAt:'2026-10-01T08:00:00'};
 const a=await app('users','admin',{'/admin/users?*':pageResult([user]),'/admin/users/1':user});await waitFor(()=>a.d.querySelector('[data-edit]'));a.d.querySelector('[data-edit]').click();a.d.querySelector('[name=active]').checked=false;a.d.querySelector('#edit-form').dispatchEvent(new a.w.Event('submit',{cancelable:true}));await waitFor(()=>a.calls.some(c=>c.opts.method==='PATCH'));const patch=a.calls.find(c=>c.opts.method==='PATCH');assert.equal(patch.path,'/admin/users/1');assert.equal(JSON.parse(patch.opts.body).active,false);a.close();
});
await test('Admin chỉ có đăng nhập, user có đăng ký',async()=>{
 const a=await app('login','admin',{},false);assert(!a.d.querySelector('a[href*="register"]'));assert.equal(a.d.querySelector('#identifier').type,'email');a.close();const b=await app('register','user',{},false);assert(b.d.querySelector('#fullName'));assert.equal(b.d.querySelector('#password').minLength,8);b.close();
});
await test('Lỗi kết nối có thông báo và nút thử lại',async()=>{
 const a=await app('history','user',{'/scans?*':new Error('offline')});await waitFor(()=>a.d.querySelector('#history .notice.error'));assert.match(a.d.querySelector('#history').textContent,/Không thể kết nối máy chủ/);assert(a.d.querySelector('[data-reload]'));a.close();
});
async function chooseImage(a,name='photo.png') {
 const input=a.d.querySelector('#file');Object.defineProperty(input,'files',{value:[new a.w.File(['image'],name,{type:'image/png'})]});
 input.dispatchEvent(new a.w.Event('change'));await waitFor(()=>a.d.querySelector('.preview'));
}
const loginResponse={data:{token:'new-test-token',account:{id:1,fullName:'Đã đăng nhập',role:'USER'}}};
async function signIn(a) {
 await waitFor(()=>a.d.querySelector('#signin-form'));
 a.d.querySelector('#signin-id').value='0912345678';a.d.querySelector('#signin-password').value='test-password';
 a.d.querySelector('#signin-form').dispatchEvent(new a.w.Event('submit',{cancelable:true}));
}
await test('Chọn luồng mới gửi pipeline cùng ảnh và khóa lựa chọn khi đang xử lý',async()=>{
 let release;const a=await app('home','user',{'/system/info':{scanApiVersion:1,pipelineApiVersion:1},'/scans':()=>new Promise(r=>release=r)});
 await chooseImage(a);const select=a.d.querySelector('#pipeline');assert.equal(select.value,'legacy');select.value='regions';
 a.d.querySelector('#scan').click();await waitFor(()=>release);
 const sent=a.calls.find(c=>c.path==='/scans').opts.body;assert.equal(sent.get('pipeline'),'regions');assert(sent.get('file'));assert(select.disabled);
 release({id:7});await waitFor(()=>!select.disabled);a.close();
});
await test('Luồng mới không âm thầm gửi sang BE cũ chưa hỗ trợ hai luồng',async()=>{
 const a=await app('home');await chooseImage(a);a.d.querySelector('#pipeline').value='regions';a.d.querySelector('#scan').click();
 await waitFor(()=>a.d.querySelector('#upload-error').textContent.includes('hai luồng'));
 assert(!a.calls.some(c=>c.path==='/scans'));assert(a.d.querySelector('.preview'));a.close();
});
await test('Kết quả và lịch sử hiển thị đúng luồng đã chọn',async()=>{
 const label='Luồng mới · YOLO11s + ResNet50 mới';
 const a=await app('result','user',{'/scans/7':{...result,pipelineKey:'regions',pipelineLabel:label}},true,'?id=7');
 await waitFor(()=>a.d.querySelector('[data-pipeline]'));assert.equal(a.d.querySelector('[data-pipeline]').textContent,label);a.close();
 const b=await app('history','user',{'/scans?*':pageResult([{...summary,pipelineKey:'regions',pipelineLabel:label}])});
 await waitFor(()=>b.d.querySelector('.scan-card'));assert.match(b.d.querySelector('.scan-card').textContent,/Luồng mới/);b.close();
});
await test('Tên file dài được giới hạn trong khung ảnh và có tooltip đầy đủ',async()=>{
 const a=await app('home');const name='camera_'.repeat(45)+'.png';await chooseImage(a,name);
 const title=a.d.querySelector('.upload-filename');assert.equal(title.title,name);assert.equal(title.textContent,name);
 const css=fs.readFileSync(new URL('assets/styles.css',frontendRoot),'utf8');
 const style=a.d.createElement('style');style.textContent=css;a.d.head.append(style);
 assert.equal(a.w.getComputedStyle(title).textOverflow,'ellipsis');assert.equal(a.w.getComputedStyle(title).whiteSpace,'nowrap');
 assert.equal(a.w.getComputedStyle(a.d.querySelector('.hero')).gridTemplateColumns,'repeat(2,minmax(0,1fr))');a.close();
});
await test('Chọn ảnh khi chưa đăng nhập: đăng nhập tại chỗ và gửi cùng ảnh',async()=>{
 const a=await app('home','user',{'/auth/login/user':loginResponse,'/scans':result},false);
 await chooseImage(a,'kept-photo.png');a.d.querySelector('#scan').click();await signIn(a);
 await waitFor(()=>a.calls.some(c=>c.path==='/scans')&&!a.d.querySelector('#scan').disabled);
 const upload=a.calls.find(c=>c.path==='/scans');assert.equal(upload.opts.body.get('file').name,'kept-photo.png');
 assert.equal(upload.opts.headers.get('Authorization'),'Bearer new-test-token');assert.match(a.d.querySelector('.account-actions').textContent,/Đã đăng nhập/);a.close();
});
await test('Đăng nhập sai hoặc hủy không làm mất ảnh đã chọn',async()=>{
 const a=await app('home','user',{'/auth/login/user':{__status:401,message:'Sai tài khoản hoặc mật khẩu'}},false);
 await chooseImage(a);a.d.querySelector('#scan').click();await signIn(a);await waitFor(()=>a.d.querySelector('#signin-error').textContent);
 assert.match(a.d.querySelector('#signin-error').textContent,/Sai tài khoản/);assert(!a.calls.some(c=>c.path==='/scans'));
 a.d.querySelector('.signin-dialog [data-close]').click();await waitFor(()=>!a.d.querySelector('#scan').disabled);
 assert(a.d.querySelector('.preview'));assert.match(a.d.querySelector('#upload-error').textContent,/Ảnh vẫn được giữ/);a.close();
});
await test('Phiên hết hạn: thông báo lý do, đăng nhập lại, gửi ảnh tối đa một lần nữa',async()=>{
 let meCount=0,uploads=0;
 const a=await app('home','user',{'/auth/me':()=>++meCount===1?{data:loginResponse.data.account}:{__status:401,message:'Token đã hết hạn'},
 '/scans':()=>++uploads===1?{__status:401,message:'Token đã hết hạn'}:result,'/auth/login/user':loginResponse});
 await chooseImage(a);a.d.querySelector('#scan').click();await waitFor(()=>a.d.querySelector('.signin-reason'));
 assert.match(a.d.querySelector('.signin-reason').textContent,/Token đã hết hạn/);await signIn(a);
 await waitFor(()=>uploads===2&&!a.d.querySelector('#scan').disabled);assert(a.d.querySelector('.preview'));assert(a.w.sessionStorage.getItem('trashsmart.user.session'));a.close();
});
await test('401 do BE lỗi nhưng phiên vẫn hợp lệ: giữ token và không chuyển đăng nhập',async()=>{
 const a=await app('home','user',{'/scans':{__status:401,message:'Unauthorized'}});await chooseImage(a);a.d.querySelector('#scan').click();
 await waitFor(()=>!a.d.querySelector('#scan').disabled);assert.match(a.d.querySelector('#upload-error').textContent,/phiên đăng nhập vẫn hợp lệ/);
 assert(a.w.sessionStorage.getItem('trashsmart.user.session'));assert(!a.d.querySelector('.signin-dialog'));assert(a.d.querySelector('.preview'));a.close();
});
await test('Lỗi upload 500/502/413 giữ ảnh, giữ phiên và hiển thị đúng lỗi',async()=>{
 for(const status of [500,502,413]) {
  const a=await app('home','user',{'/scans':{__status:status,message:`Upload error ${status}`}});await chooseImage(a);a.d.querySelector('#scan').click();
  await waitFor(()=>!a.d.querySelector('#scan').disabled);assert.match(a.d.querySelector('#upload-error').textContent,new RegExp(String(status)));
  assert(a.w.sessionStorage.getItem('trashsmart.user.session'));assert(a.d.querySelector('.preview'));assert(!a.d.querySelector('.signin-dialog'));a.close();
 }
});
await test('Trang con giữ header cả khi kiểm tra phiên hoặc tải dữ liệu lỗi',async()=>{
 for(const p of ['history','result']) {
  const a=await app(p,'user',{'/auth/me':new Error('offline')},true,p==='result'?'?id=7':'');
  assert(a.d.querySelector('header.topbar'));assert.equal(a.d.querySelectorAll('nav.nav a').length,3);
  assert(a.d.querySelector('#main .notice.error'));assert(a.d.querySelector('footer'));
  assert(a.d.querySelector('nav a[href*="history.html"]').href.includes('v=20261107-hitl-adminverify'));a.close();
 }
 const b=await app('history','user',{'/scans?*':new Error('offline')});
 await waitFor(()=>b.d.querySelector('#history .notice.error'));assert(b.d.querySelector('header.topbar'));b.close();
});
await test('Nhận ra BE cũ trước khi upload và giữ ảnh cùng phiên đăng nhập',async()=>{
 const a=await app('home','user',{'/system/info':{__status:401}});await chooseImage(a);a.d.querySelector('#scan').click();
 await waitFor(()=>!a.d.querySelector('#scan').disabled);assert.match(a.d.querySelector('#upload-error').textContent,/BE đang chạy bản cũ/);
 assert(!a.calls.some(c=>c.path==='/scans'));assert(a.w.sessionStorage.getItem('trashsmart.user.session'));assert(a.d.querySelector('.preview'));a.close();
});
await test('Ba trang user cùng tải đúng phiên bản shell và tài nguyên',async()=>{
 for(const name of ['index','history','result_analys']) {
  const html=fs.readFileSync(new URL(`User/${name}.html`,frontendRoot),'utf8');
  assert(html.includes('../assets/app.js?v=20261107-hitl-adminverify'));assert(html.includes('../assets/styles.css?v=20261107-hitl-adminverify'));
  assert(!html.includes('SMARTDISPOSAL'));assert(html.includes('data-area="user"'));
 }
});
const ownProfile={id:1,fullName:'Admin Profile',phone:'0912345678',email:'admin@example.com',role:'ADMIN'};
await test('Admin có trang hồ sơ riêng và liên kết trên header/sidebar',async()=>{
 const a=await app('profile','admin',{'/admin/profile':ownProfile});await waitFor(()=>a.d.querySelector('#profile-form'));
 assert(a.d.querySelector('.account-profile-link'));assert(a.d.querySelector('.sidebar a[aria-current=page]').href.includes('profile.html'));
 assert.equal(a.d.querySelector('#profile-email').value,ownProfile.email);assert(a.d.querySelector('#password-form'));a.close();
});
await test('Lưu hồ sơ cập nhật tên trên header và phiên đăng nhập',async()=>{
 const changed={...ownProfile,fullName:'Admin Changed'};
 const a=await app('profile','admin',{'/admin/profile':(p,o)=>o.method==='PATCH'?{token:'profile-token',account:changed}:ownProfile});
 await waitFor(()=>a.d.querySelector('#profile-form'));a.d.querySelector('#profile-name').value=changed.fullName;
 a.d.querySelector('#profile-form').dispatchEvent(new a.w.Event('submit',{cancelable:true}));
 await waitFor(()=>a.d.querySelector('#profile-success').textContent);
 assert.equal(a.d.querySelector('.account-name').textContent,changed.fullName);assert.equal(a.d.querySelector('[data-profile-name]').textContent,changed.fullName);
 assert.equal(JSON.parse(a.w.sessionStorage.getItem('trashsmart.admin.session')).token,'profile-token');
 assert(!Object.keys(JSON.parse(a.calls.find(c=>c.opts.method==='PATCH').opts.body)).includes('id'));a.close();
});
await test('Đổi email yêu cầu mật khẩu hiện tại và lỗi không làm mất dữ liệu nhập',async()=>{
 const a=await app('profile','admin',{'/admin/profile':(p,o)=>o.method==='PATCH'?{__status:409,message:'Email đã được sử dụng'}:ownProfile});
 await waitFor(()=>a.d.querySelector('#profile-form'));const email=a.d.querySelector('#profile-email');email.value='new@example.com';email.dispatchEvent(new a.w.Event('input'));
 assert(a.d.querySelector('#profile-confirm-password').required);a.d.querySelector('#profile-confirm-password').value='current-password';
 a.d.querySelector('#profile-form').dispatchEvent(new a.w.Event('submit',{cancelable:true}));await waitFor(()=>a.d.querySelector('#profile-error').textContent);
 assert.match(a.d.querySelector('#profile-error').textContent,/Email đã được sử dụng/);assert.equal(email.value,'new@example.com');assert(!a.d.querySelector('.signin-dialog'));a.close();
});
await test('Xác nhận mật khẩu không khớp bị chặn trước khi gọi API',async()=>{
 const a=await app('profile','admin',{'/admin/profile':ownProfile});await waitFor(()=>a.d.querySelector('#password-form'));
 a.d.querySelector('#password-current').value='old-password';a.d.querySelector('#password-new').value='new-password';a.d.querySelector('#password-confirm').value='different-password';
 a.d.querySelector('#password-form').dispatchEvent(new a.w.Event('submit',{cancelable:true}));assert.match(a.d.querySelector('#password-error').textContent,/chưa khớp/);
 assert(!a.calls.some(c=>c.path==='/admin/profile/password'));a.close();
});
await test('Đổi mật khẩu lưu token mới và xóa các ô mật khẩu sau khi thành công',async()=>{
 const a=await app('profile','admin',{'/admin/profile':ownProfile,'/admin/profile/password':{token:'rotated-password-token',account:ownProfile}});
 await waitFor(()=>a.d.querySelector('#password-form'));a.d.querySelector('#password-current').value='old-password';a.d.querySelector('#password-new').value='new-password';a.d.querySelector('#password-confirm').value='new-password';
 a.d.querySelector('#password-form').dispatchEvent(new a.w.Event('submit',{cancelable:true}));await waitFor(()=>a.d.querySelector('#password-success').textContent);
 assert.equal(a.d.querySelector('#password-current').value,'');assert.equal(a.d.querySelector('#password-new').value,'');
 assert.equal(JSON.parse(a.w.sessionStorage.getItem('trashsmart.admin.session')).token,'rotated-password-token');assert.match(a.d.querySelector('#password-success').textContent,/phiên đăng nhập cũ/);a.close();
});
await test('Bộ chọn ảnh hỗ trợ WebP và gửi nguyên file qua API',async()=>{
 const a=await app('home','user',{'/scans':result});const input=a.d.querySelector('#file');
 assert(input.accept.includes('.webp'));assert(input.accept.includes('image/webp'));
 const file=new a.w.File(['webp-fixture'],'can.webp',{type:'image/webp'});Object.defineProperty(input,'files',{value:[file]});
 input.dispatchEvent(new a.w.Event('change'));await waitFor(()=>a.d.querySelector('.preview'));a.d.querySelector('#scan').click();
 await waitFor(()=>a.calls.some(c=>c.path==='/scans')&&!a.d.querySelector('#scan').disabled);
 const sent=a.calls.find(c=>c.path==='/scans').opts.body.get('file');assert.equal(sent.name,'can.webp');assert.equal(sent.type,'image/webp');a.close();
});
await test('WebP vẫn chọn được nếu Windows không cung cấp MIME',async()=>{
 const a=await app('home');const input=a.d.querySelector('#file');Object.defineProperty(input,'files',{value:[new a.w.File(['image'],'PHOTO.WEBP')]});
 input.dispatchEvent(new a.w.Event('change'));await waitFor(()=>a.d.querySelector('.preview'));assert.equal(a.d.querySelector('#upload-error').textContent,'');a.close();
});
await test('Bộ chọn vẫn chặn định dạng ngoài danh sách hỗ trợ',async()=>{
 const a=await app('home');const input=a.d.querySelector('#file');Object.defineProperty(input,'files',{value:[new a.w.File(['image'],'photo.gif',{type:'image/gif'})]});
 input.dispatchEvent(new a.w.Event('change'));assert.match(a.d.querySelector('#upload-error').textContent,/JPG, PNG hoặc WebP/);assert(!a.d.querySelector('.preview'));a.close();
});
const queueCase={id:'case-1',scanId:7,detectionId:9,modelVersion:'exp-hitl',imageUrl:'https://example.com/a.jpg',imageWidth:100,imageHeight:200,partType:'label',predictedMaterial:'paper',materialConfidence:.54,detectionConfidence:.9,x1:20,y1:50,x2:80,y2:100,feedbackState:'PENDING',humanMaterial:'plastic',verificationBasis:'PHYSICAL_CHECK',regionCorrect:true,trainingConsent:true,humanNote:'Đã bóc nhãn',revision:1};
const hitlQueue=c=>({items:[c],total:1,page:0,totalPages:1,pending:1,approved:0,rejected:0});
await test('Admin duyệt đúng case/revision và chỉ mở nút học khi đủ điều kiện',async()=>{
 const a=await app('learning','admin',{'/admin/learning?*':hitlQueue(queueCase),'/admin/learning/case-1/review':{feedbackState:'APPROVED'}});
 await waitFor(()=>a.d.querySelector('[data-hitl-review]'));assert(a.d.querySelector('.sidebar a[aria-current=page]').href.includes('learning.html'));
 const form=a.d.querySelector('[data-hitl-review]'),button=form.querySelector('[value=APPROVE]');assert.equal(button.disabled,false);
 form.dispatchEvent(new a.w.SubmitEvent('submit',{bubbles:true,cancelable:true,submitter:button}));await waitFor(()=>a.calls.some(c=>c.path.endsWith('/review')));
 assert.deepEqual(JSON.parse(a.calls.find(c=>c.path.endsWith('/review')).opts.body),{decision:'APPROVE',note:'',revision:1});await waitFor(()=>a.d.querySelector('[data-hitl-review]'));a.close();
});
await test('Admin không duyệt nhãn unknown hoặc thiếu đồng ý; ghi chú được escape',async()=>{
 const a=await app('learning','admin',{'/admin/learning?*':hitlQueue({...queueCase,humanMaterial:'unknown',trainingConsent:false,humanNote:'<img src=x onerror=alert(1)>'})});
 await waitFor(()=>a.d.querySelector('[data-hitl-review]'));assert(a.d.querySelector('[value=APPROVE]').disabled);
 assert.equal(a.d.querySelectorAll('.hitl-review img').length,1);assert.match(a.d.querySelector('.hitl-review').textContent,/<img src=x/);a.close();
});
await test('Admin xuất danh sách rỗng không báo đã huấn luyện model',async()=>{
 const a=await app('learning','admin',{'/admin/learning?*':hitlQueue(queueCase),'/admin/learning/export?*':{records:[],nextPage:null,total:0}});
 await waitFor(()=>a.d.querySelector('[data-hitl-export]'));a.d.querySelector('[data-hitl-export]').click();await waitFor(()=>a.d.querySelector('.toast'));
 assert.match(a.d.querySelector('.toast').textContent,/Chưa có nhãn/);a.close();
});

await test('Admin có thể xác nhận nhãn chỉ xem hình bằng căn cứ riêng và ghi chú',async()=>{
 const a=await app('learning','admin',{'/admin/learning?*':hitlQueue({...queueCase,verificationBasis:'VISUAL_ONLY'}),'/admin/learning/case-1/review':{feedbackState:'APPROVED'}});
 await waitFor(()=>a.d.querySelector('[data-hitl-review]'));const form=a.d.querySelector('[data-hitl-review]'),button=form.querySelector('[value=APPROVE]');
 assert(button.disabled);form.elements.adminBasis.value='VISUAL_REVIEW';form.elements.adminBasis.dispatchEvent(new a.w.Event('change',{bubbles:true}));assert(button.disabled);
 form.elements.confirmedCorrect.checked=true;form.elements.confirmedCorrect.dispatchEvent(new a.w.Event('change',{bubbles:true}));assert(button.disabled);
 form.elements.note.value='Đã đối chiếu ảnh nhãn và xác nhận là nhựa';form.elements.note.dispatchEvent(new a.w.Event('input',{bubbles:true}));assert.equal(button.disabled,false);
 form.dispatchEvent(new a.w.SubmitEvent('submit',{bubbles:true,cancelable:true,submitter:button}));await waitFor(()=>a.calls.some(c=>c.path.endsWith('/review')));
 const sent=JSON.parse(a.calls.find(c=>c.path.endsWith('/review')).opts.body);assert.equal(sent.verificationBasis,'VISUAL_REVIEW');assert.equal(sent.confirmedCorrect,true);
 await waitFor(()=>a.d.querySelector('[data-hitl-review]'));a.close();
});
await test('Admin xác nhận độc lập vẫn không thay thế sự đồng ý dùng ảnh để học',async()=>{
 const a=await app('learning','admin',{'/admin/learning?*':hitlQueue({...queueCase,verificationBasis:'VISUAL_ONLY',trainingConsent:false})});
 await waitFor(()=>a.d.querySelector('[data-hitl-review]'));const form=a.d.querySelector('[data-hitl-review]');
 form.elements.adminBasis.value='PHYSICAL_CHECK';form.elements.confirmedCorrect.checked=true;form.elements.note.value='Đã kiểm tra trực tiếp';
 form.elements.note.dispatchEvent(new a.w.Event('input',{bubbles:true}));assert(form.querySelector('[value=APPROVE]').disabled);a.close();
});

function withAttributes(){
 const known=(value)=>({value,confidence:.91,status:'KNOWN',source:'MODEL',verified:false});
 return {...result,analysisMode:'bottle_attributes',detections:[{...result.detections[0],objectStatus:'BOTTLE',detectorConfidence:.88,attributes:{bodyMaterial:known('plastic'),capPresence:known('present'),capMaterial:{value:'unknown',status:'MODEL_UNAVAILABLE',source:'MODEL',verified:false},labelPresence:known('absent'),labelMaterial:{value:'not_applicable',status:'NOT_APPLICABLE',source:'MODEL',verified:false}},guidance:{steps:['Kiểm tra vật liệu nắp.'],source:'Đồ thị tri thức',graphVersion:'test',paths:[]}}]};
}
await test('Luồng mới giữ tên vật thể và hiện vật liệu từng bộ phận mà không thêm lượt gọi AI',async()=>{
 const r=withAttributes();r.analysisMode='object_part_cascade';r.detections[0].objectLabel='bottle';
 r.detections[0].labelDisplay='Chai thử nghiệm · nhựa';
 r.detections[0].components=[{partType:'cap',material:'metal',detectionConfidence:.94,materialConfidence:.87},{partType:'label',material:'unknown',detectionConfidence:.92,materialConfidence:.99}];
 const a=await app('result','user',{'/scans/7':r},true,'?id=7');await waitFor(()=>a.d.querySelector('.detection'));
 assert.match(a.d.querySelector('.detection').textContent,/Chai thử nghiệm/);
 const parts=a.d.querySelector('[aria-label="Các vùng bộ phận đã phát hiện"]');assert(parts);
 assert.match(parts.textContent,/Nắp chai/);assert.match(parts.textContent,/Nhãn dán/);assert.match(parts.textContent,/Cần kiểm tra thêm/);
 assert(!a.calls.some(c=>c.path.endsWith('/detailed')));a.close();
});
await test('Một lượt quét hiện năm thuộc tính và không gọi nhánh chi tiết',async()=>{
 const a=await app('result','user',{'/scans/7':withAttributes()},true,'?id=7');await waitFor(()=>a.d.querySelectorAll('[data-attribute]').length===5);
 assert.equal(a.d.querySelectorAll('.detection').length,1);assert.equal(a.d.querySelector('[data-detail-tab]'),null);assert(!a.calls.some(c=>c.path.endsWith('/detailed')));
 assert.match(a.d.querySelector('[data-attribute=capMaterial]').textContent,/Chưa hỗ trợ tự động/);assert.match(a.d.querySelector('[data-attribute=labelMaterial]').textContent,/Không áp dụng/);a.close();
});
await test('Xác nhận thuộc tính gửi đúng JSON, giữ không áp dụng theo sự hiện diện',async()=>{
 let release;const a=await app('result','user',{'/scans/7':withAttributes(),'/scans/7/attributes/9':()=>new Promise(r=>release=r)},true,'?id=7');await waitFor(()=>a.d.querySelector('[data-attribute-form]'));
 const form=a.d.querySelector('[data-attribute-form]');form.elements.verificationBasis.value='PHYSICAL_CHECK';form.elements.capPresence.value='absent';form.dispatchEvent(new a.w.Event('change',{bubbles:true}));
 assert.equal(form.elements.capMaterial.value,'not_applicable');assert.equal(form.elements.capMaterial.disabled,true);
 form.dispatchEvent(new a.w.Event('submit',{bubbles:true,cancelable:true}));form.dispatchEvent(new a.w.Event('submit',{bubbles:true,cancelable:true}));await waitFor(()=>release);
 const calls=a.calls.filter(c=>c.path==='/scans/7/attributes/9');assert.equal(calls.length,1);const body=JSON.parse(calls[0].opts.body);assert.equal(body.isBottle,true);assert.equal(body.verificationBasis,'PHYSICAL_CHECK');assert.equal(body.attributes.capMaterial,'not_applicable');
 release({});await waitFor(()=>a.calls.filter(c=>c.path==='/scans/7').length===2);a.close();
});
await test('Lượt quét cũ không tự suy diễn nắp hoặc nhãn',async()=>{
 const a=await app('result','user',{},true,'?id=7');await waitFor(()=>a.d.querySelector('.detection'));assert.equal(a.d.querySelectorAll('[data-attribute]').length,0);assert.match(a.d.querySelector('.detection').textContent,/chưa lưu năm thuộc tính/);a.close();
});
await test('Gợi ý và giá trị thuộc tính không chèn được HTML',async()=>{
 const r=withAttributes();r.detections[0].guidance.steps=['<img src=x onerror=alert(1)>'];r.detections[0].attributes.capMaterial.value='<script>alert(1)</script>';
 const a=await app('result','user',{'/scans/7':r},true,'?id=7');await waitFor(()=>a.d.querySelector('[data-attribute]'));assert.equal(a.d.querySelectorAll('#result script,#result [onerror]').length,0);a.close();
});
await test('Admin thống kê bộ phận riêng với vật thể',async()=>{
 const s={...statistics,totalComponents:3,componentsNeedingConfirmation:1,componentMaterials:[{label:'metal',count:1},{label:'glass',count:1},{label:'unknown',count:1}]};
 const a=await app('statistics','admin',{'/admin/statistics?*':s});await waitFor(()=>a.d.querySelector('.component-statistics'));assert.equal(a.d.querySelectorAll('.component-statistics').length,1);assert.match(a.d.querySelector('.component-statistics').textContent,/3 bộ phận/);assert.match(a.d.querySelector('.component-statistics').textContent,/không cộng vào số chai/);a.close();
});

await test('Xác nhận của người dùng và dự đoán ban đầu được phân biệt',async()=>{
 const r=withAttributes(),d=r.detections[0];d.predictedAttributes=structuredClone(d.attributes);d.attributes.bodyMaterial={value:'glass',status:'KNOWN',source:'HUMAN',verified:true};
 const a=await app('result','user',{'/scans/7':r},true,'?id=7');await waitFor(()=>a.d.querySelector('[data-attribute=bodyMaterial]'));
 const row=a.d.querySelector('[data-attribute=bodyMaterial]');assert.match(row.textContent,/Thủy tinh/);assert.match(row.textContent,/Dự đoán AI ban đầu: Nhựa/);assert.match(row.textContent,/Đã xác nhận/);a.close();
});
await test('Rác chung giữ nhãn vật liệu và chưa hiển thị thuộc tính bộ phận chai',async()=>{
 const r=withAttributes();r.detections[0].objectStatus='NEEDS_CONFIRM';
 const a=await app('result','user',{'/scans/7':r},true,'?id=7');await waitFor(()=>a.d.querySelector('.detection'));
 assert.match(a.d.querySelector('.detection h3').textContent,/Rác nhựa/);
 assert.equal(a.d.querySelectorAll('[data-attribute]').length,0);
 assert(a.d.querySelector('[data-attribute-form]'));a.close();
});
await test('Vật thể xác nhận không phải chai vẫn hiển thị là rác',async()=>{
 const r=withAttributes();r.detections[0].objectStatus='NOT_BOTTLE';r.detections[0].guidance=null;
 const a=await app('result','user',{'/scans/7':r},true,'?id=7');await waitFor(()=>a.d.querySelector('.detection'));
 assert.match(a.d.querySelector('.detection h3').textContent,/Rác nhựa/);
 assert.match(a.d.querySelector('.detection .eyebrow').textContent,/VÙNG RÁC/);
 assert.equal(a.d.querySelectorAll('[data-attribute]').length,0);a.close();
});
await test('Tiếng Việt đúng và các điểm YOLO, loại vật thể, vật liệu được phân biệt',async()=>{
 const r=withAttributes();r.pipelineKey='regions';r.detections[0].objectConfidence=.67;r.detections[0].detectorConfidence=.93;
 r.detections[0].attributes.bodyMaterial={value:'glass',confidence:.84,status:'KNOWN',source:'MODEL',verified:false};
 r.detections[0].components=[{partType:'body',material:'glass',materialSource:'WHOLE_OBJECT',detectionConfidence:.91,materialConfidence:.84},
   {partType:'label',material:'unknown',materialUnknownReason:'UNSUPPORTED_REGION',detectionConfidence:.92,materialConfidence:.62}];
 const a=await app('result','user',{'/scans/7':r},true,'?id=7');await waitFor(()=>a.d.querySelector('[data-score=object]'));
 assert.match(a.d.querySelector('[data-score=detector]').textContent,/YOLO11s.*93%/);
 assert.match(a.d.querySelector('[data-score=object]').textContent,/ResNet50.*loại vật thể.*67%/);
 assert.match(a.d.querySelector('.confidence').textContent,/84%.*ResNet50/s);
 const parts=a.d.querySelectorAll('[aria-label="Các vùng bộ phận đã phát hiện"] .component-row');
 assert.match(parts[0].textContent,/Thân chai.*Thủy tinh.*toàn chai/s);
 assert.match(parts[1].textContent,/Mô hình đang dùng chưa hỗ trợ phân loại vật liệu/);assert(!parts[1].textContent.includes('62%'));
 assert(!a.d.querySelector('#result').textContent.includes('?? tin c?y'));
 assert.match(a.d.querySelector('#result').textContent,/không phải độ chính xác/);a.close();
});
await test('Vật liệu điểm thấp giải thích đúng lý do chờ xác nhận',async()=>{
 const r=withAttributes();r.detections[0].components=[{partType:'cap',material:'unknown',materialUnknownReason:'LOW_CONFIDENCE',detectionConfidence:.9,materialConfidence:.42}];
 const a=await app('result','user',{'/scans/7':r},true,'?id=7');await waitFor(()=>a.d.querySelector('[aria-label="Các vùng bộ phận đã phát hiện"]'));
 const text=a.d.querySelector('[aria-label="Các vùng bộ phận đã phát hiện"]').textContent;
 assert.match(text,/ResNet50.*42%.*chưa đạt ngưỡng/);a.close();
});
await test('Xác nhận bộ phận trong luồng mới gửi nhãn một lần, giữ trạng thái chờ duyệt',async()=>{
 const r=withAttributes();r.detections[0].components=[{partType:'label',material:'unknown',detectionConfidence:.9,materialConfidence:.62,learningCaseId:'new-label',feedbackState:'OPEN',feedbackRevision:0}];
 let release;const a=await app('result','user',{'/scans/7':r,'/scans/7/learning/new-label/feedback':()=>new Promise(resolve=>release=resolve)},true,'?id=7');
 await waitFor(()=>a.d.querySelector('[data-hitl-form]'));const form=a.d.querySelector('[data-hitl-form]');
 assert.equal(form.elements.trainingConsent.checked,false);form.querySelector('[name=material][value=plastic]').checked=true;
 form.elements.verificationBasis.value='PHYSICAL_CHECK';form.elements.regionCorrect.checked=true;form.elements.trainingConsent.checked=true;
 form.dispatchEvent(new a.w.Event('submit',{bubbles:true,cancelable:true}));form.dispatchEvent(new a.w.Event('submit',{bubbles:true,cancelable:true}));
 await waitFor(()=>release);const sent=a.calls.filter(c=>c.path.endsWith('/feedback'));assert.equal(sent.length,1);
 assert.equal(JSON.parse(sent[0].opts.body).material,'plastic');assert.equal(JSON.parse(sent[0].opts.body).trainingConsent,true);
 release({feedbackState:'PENDING',humanMaterial:'plastic',revision:1});await waitFor(()=>a.d.querySelector('.hitl-feedback strong'));
 assert.match(a.d.querySelector('.hitl-feedback').textContent,/Chờ admin duyệt/);assert.equal(r.detections[0].components[0].material,'unknown');a.close();
});
await test('Đóng góp nhãn từ xác nhận chai cần đồng ý riêng và kiểm tra khung vùng',async()=>{
 const r=withAttributes();Object.assign(r.detections[0],{learningCaseId:'whole',feedbackState:'OPEN',feedbackRevision:0});
 const a=await app('result','user',{'/scans/7':r,'/scans/7/attributes/9':{}},true,'?id=7');await waitFor(()=>a.d.querySelector('[data-attribute-form]'));
 const form=a.d.querySelector('[data-attribute-form]');assert.equal(form.elements.trainingConsent.checked,false);
 form.elements.verificationBasis.value='PHYSICAL_CHECK';form.elements.trainingConsent.checked=true;
 form.dispatchEvent(new a.w.Event('submit',{bubbles:true,cancelable:true}));assert.match(form.querySelector('[data-attribute-error]').textContent,/khung vùng/);
 assert(!a.calls.some(c=>c.path.includes('/attributes/')));form.elements.regionsCorrect.checked=true;
 form.dispatchEvent(new a.w.Event('submit',{bubbles:true,cancelable:true}));await waitFor(()=>a.calls.some(c=>c.path.includes('/attributes/')));
 const body=JSON.parse(a.calls.find(c=>c.path.includes('/attributes/')).opts.body);assert.equal(body.trainingConsent,true);assert.equal(body.regionsCorrect,true);
 await waitFor(()=>a.d.querySelector('.toast'));assert.match(a.d.querySelector('.toast').textContent,/chưa được huấn luyện lại/);a.close();
});
console.log(`${tests.length} frontend flows passed.`);
