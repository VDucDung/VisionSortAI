// One scan returns whole-object and part crops classified by one ResNet50.
export function createResults(context) {
  const names={bodyMaterial:'Vật liệu thân chai',capPresence:'Có nắp chai',capMaterial:'Vật liệu nắp',labelPresence:'Có nhãn dán',labelMaterial:'Vật liệu nhãn'};
  const esc=v=>context.ui.escape(String(v ?? ''));
  const valueName=v=>({unknown:'Chưa xác định',not_applicable:'Không áp dụng',present:'Có',absent:'Không có'})[v] || context.ui.materialName(v);
  function materialExplanation(value,source,reason,score){
    if(source==='HUMAN')return value==='unknown'?'Chưa xác định sau kiểm tra của người dùng.':'Người dùng đã kiểm tra và xác nhận vật liệu.';
    if(source==='WHOLE_OBJECT')return `Vật liệu thân lấy từ dự đoán toàn chai của ResNet50${Number.isFinite(score)?' · '+context.ui.percent(score):''}.`;
    if(reason==='UNSUPPORTED_REGION')return 'Mô hình đang dùng chưa hỗ trợ phân loại vật liệu cho vùng này với chất lượng đã được kiểm tra. Điểm đầu ra chưa đủ cơ sở để kết luận.';
    if(value==='unknown')return reason==='LOW_CONFIDENCE'?`Điểm vật liệu cao nhất của ResNet50${Number.isFinite(score)?' là '+context.ui.percent(score):''}, chưa đạt ngưỡng chấp nhận. Cần kiểm tra thêm.`:'Chưa đủ căn cứ xác định vật liệu. Cần kiểm tra thêm.';
    return `ResNet50 · phân loại vật liệu${Number.isFinite(score)?': '+context.ui.percent(score):''}.`;
  }
  function partsMarkup(d){
    if(!Array.isArray(d.components) || !d.components.length)return '';
    const partNames={cap:'Nắp chai',body:'Thân chai',label:'Nhãn dán'};
    return `<section class="components" aria-label="Các vùng bộ phận đã phát hiện"><h4>Bộ phận trong ảnh</h4>${d.components.map(c=>`<div class="component-row"><div class="component-heading"><strong>${esc(partNames[c.partType] || c.partType)}</strong><span>${esc(valueName(c.material || 'unknown'))}</span></div><p class="small muted">YOLO · định vị bộ phận: ${context.ui.percent(c.detectionConfidence)}</p><p class="small muted">${esc(materialExplanation(c.material,c.materialSource,c.materialUnknownReason,c.materialConfidence))}</p>${context.learning.hitlMarkup(c)}</div>`).join('')}</section>`;
  }
  function attributesMarkup(d){
    if(!d.attributes || !Object.keys(d.attributes).length)return '<p class="small muted">Lượt quét cũ chưa lưu năm thuộc tính. Hãy quét ảnh mới.</p>';
    if(['NEEDS_CONFIRM','NOT_BOTTLE'].includes(d.objectStatus))return `<p class="small muted">Đã phân loại nhóm vật liệu của vùng rác. Thông tin nắp và nhãn chỉ áp dụng khi đối tượng được xác nhận là chai.</p>${confirmationMarkup(d)}`;
    return `<section class="components" aria-label="Năm thuộc tính của chai"><h4>Thông tin chi tiết</h4>${Object.entries(names).map(([key,name])=>{
      const a=d.attributes[key] || {value:'unknown',status:'UNKNOWN'}; const predicted=d.predictedAttributes?.[key];
      const part=d.components?.find(c=>key===c.partType+'Material');
      const explanation=a.source==='HUMAN'?(a.verified?'Đã xác nhận trực tiếp':'Chưa xác định sau kiểm tra'):a.status==='MODEL_UNAVAILABLE'?'Chưa hỗ trợ tự động xác định thuộc tính này. Bạn có thể xác nhận bên dưới':a.status==='NOT_APPLICABLE'?'Bộ phận không có':key.endsWith('Presence')?(a.value==='unknown'?'Chưa quan sát được đủ rõ để kết luận.':`YOLO · quan sát bộ phận: ${context.ui.percent(a.confidence)}`):materialExplanation(a.value,part?.materialSource,part?.materialUnknownReason || d.materialUnknownReason,a.confidence);
      return `<div class="component-row" data-attribute="${key}"><div class="component-heading"><strong>${name}</strong><span class="status ${['UNKNOWN','MODEL_UNAVAILABLE'].includes(a.status)?'pending':''}">${esc(valueName(a.value))}</span></div><p class="small muted">${esc(explanation)}</p>${a.source==='HUMAN'&&predicted?`<p class="small muted">Dự đoán AI ban đầu: ${esc(valueName(predicted.value))}${Number.isFinite(predicted.confidence)?' · '+context.ui.percent(predicted.confidence):''}</p>`:''}</div>`;
    }).join('')}</section>${confirmationMarkup(d)}`;
  }
  function confirmationMarkup(d){
    return `<details class="attribute-confirmation"><summary>Xác nhận hoặc sửa thông tin chai</summary><form data-attribute-form="${d.id}"><p class="small muted">Chỉ xác nhận vật liệu đã kiểm tra trực tiếp hoặc có thông tin sản phẩm đáng tin cậy. Giữ Chưa xác định khi thiếu căn cứ.</p><label>Đây có phải là chai?<select name="isBottle"><option value="">Chọn xác nhận</option><option value="true" ${['BOTTLE','CONFIRMED_BOTTLE'].includes(d.objectStatus)?'selected':''}>Là chai</option><option value="false">Không phải chai</option></select></label>${Object.entries(names).map(([key,name])=>{
      const values=key.endsWith('Presence')?['unknown','present','absent']:['unknown','glass','metal','paper','plastic',...(key==='bodyMaterial'?[]:['not_applicable'])];
      return `<label>${name}<select name="${key}">${values.map(v=>`<option value="${v}" ${d.attributes[key]?.value===v?'selected':''}>${esc(valueName(v))}</option>`).join('')}</select></label>`;
    }).join('')}<label>Căn cứ xác nhận<select name="verificationBasis"><option value="">Chọn căn cứ</option><option value="PHYSICAL_CHECK">Đã kiểm tra vật thể trực tiếp</option><option value="PRODUCT_INFORMATION">Thông tin trên bao bì hoặc sản phẩm</option></select></label>${d.learningCaseId?'<label class="hitl-option"><input type="checkbox" name="trainingConsent"/> Tôi đồng ý dùng ảnh và vật liệu đã xác nhận để cải thiện mô hình</label><label class="hitl-option"><input type="checkbox" name="regionsCorrect"/> Tôi đã kiểm tra các khung vật thể và bộ phận được đánh dấu đúng</label><p class="small muted">Nhãn đóng góp sẽ chờ quản trị viên duyệt để dùng trong đợt huấn luyện tiếp theo. Lưu xác nhận chưa làm thay đổi trọng số đang chạy.</p>':'<p class="small muted">Lượt quét này chưa có hồ sơ vùng ảnh để đóng góp dữ liệu học. Có thể quét lại ảnh để tạo hồ sơ mới.</p>'}<button type="submit" class="btn secondary">Lưu xác nhận</button><p data-attribute-error class="small" role="alert"></p></form></details>`;
  }
  function detectionMarkup(d,i,r){
    const steps=d.guidance?.steps;
    const body=d.attributes?.bodyMaterial;
    const generic=['NEEDS_CONFIRM','NOT_BOTTLE'].includes(d.objectStatus);
    const title=d.objectLabel?d.labelDisplay:body?(body.status==='KNOWN'?`${generic?'Rác':'Chai'} ${valueName(body.value).toLowerCase()}`:`${generic?'Rác':'Chai'} chưa xác định vật liệu`):d.labelDisplay || context.ui.materialName(d.label);
    const score=body?(body.status==='KNOWN'?(body.verified?'Đã xác nhận':context.ui.percent(body.confidence)):'Chưa rõ'):d.label==='unknown'?'Chưa rõ':context.ui.percent(d.confidence);
    const detectorName=r.pipelineKey==='legacy'?'YOLO11n':r.pipelineKey==='regions'||r.analysisMode==='object_part_cascade'?'YOLO11s':'YOLO';
    return `<article class="detection">
      <div class="detection-top">${context.ui.materialIcon(d.label)}<div><span class="eyebrow">${generic?'VÙNG RÁC':'CHAI'} ${String(i+1).padStart(2,'0')}</span><h3>${esc(title)}</h3></div><div class="confidence"><strong>${score}</strong><p>${body?.source==='HUMAN'?'Người dùng xác nhận':`ResNet50 · ${generic?'vật liệu vùng rác':'vật liệu thân'}`}</p></div></div>
      <span class="status ${d.status==='NEEDS_CONFIRM'?'pending':''}">${d.status==='NEEDS_CONFIRM'?'Cần kiểm tra thêm':'Đã phân tích'}</span>
      ${d.objectStatus==='NEEDS_CONFIRM'?'<p class="small">Nếu vật thể là chai, xác nhận để xem và bổ sung thông tin nắp, nhãn. Nếu không phải chai, chọn Không phải chai để giữ kết quả phân loại rác.</p>':''}
      ${Number.isFinite(d.detectorConfidence)?`<p class="small muted" data-score="detector">${detectorName} · độ tin cậy định vị: ${context.ui.percent(d.detectorConfidence)}</p>`:''}
      ${Number.isFinite(d.objectConfidence)?`<p class="small muted" data-score="object">${esc(d.objectSource || 'ResNet50')} · độ tin cậy ${d.objectSource==='YOLO11s'?'loại bộ phận':'loại vật thể'}: ${context.ui.percent(d.objectConfidence)}</p>`:''}
      ${d.label==='unknown'?`<p class="small muted">${esc(materialExplanation('unknown',null,d.materialUnknownReason,d.confidence))}</p>`:''}
      ${context.learning.hitlMarkup({...d,partType:d.regionType || 'object'})}
      ${partsMarkup(d)}${attributesMarkup(d)}
      <div class="guidance"><strong>Gợi ý xử lý có điều kiện</strong>${Array.isArray(steps)?`<ul>${steps.map(s=>`<li>${esc(s)}</li>`).join('')}</ul><p class="small muted">${esc(d.guidance.source)}</p><details><summary>Căn cứ của gợi ý</summary>${(d.guidance.paths || []).map(p=>`<p class="small">${esc((names[p[1]] || 'Bộ phận')+' → '+valueName(p[2])+' → hướng thu gom → cần nơi tiếp nhận chấp thuận')}</p>`).join('') || '<p class="small">Chưa đủ thuộc tính để liên kết hướng xử lý.</p>'}</details>`:esc(d.action || 'Kiểm tra vật liệu và yêu cầu của điểm thu gom.')}</div>
    </article>`;
  }
  function resultMarkup(r,modal=false){
    return pipelineMarkup(r)+resultContent(r,modal);
  }
  function pipelineMarkup(r){return r.pipelineLabel?`<p class="notice" data-pipeline="${esc(r.pipelineKey || "legacy")}">${esc(r.pipelineLabel)}</p>`:"";}
  function resultContent(r,modal=false){
    if(r.status!=='DONE')return `<div class="notice ${r.status==='ERROR'?'error':'warning'}">${context.ui.icon('info')}<span>${esc(r.errorMessage || 'Lượt quét đang chờ xử lý.')}</span></div><div class="result-photo"><img src="${context.ui.imageUrl(r.cloudinaryUrl)}" alt="Ảnh của lượt quét"/></div><button class="btn primary" data-retry="${r.id}">Phân tích lại lượt quét này</button>`;
    if(!r.count)return `<div class="result-layout"><div class="result-photo"><img src="${context.ui.imageUrl(r.cloudinaryUrl)}" alt="Ảnh đã phân tích"/></div>${context.ui.empty('Chưa tìm thấy rác','Thử chụp gần hơn, đặt vật thể trên nền đơn giản và đảm bảo đủ sáng.',modal?'':`<a class="btn primary" href="index.html">Chụp ảnh khác</a>`)}</div>`;
    const knownCount=r.detections.filter(d=>d.attributes?.bodyMaterial?.status==='KNOWN'||Object.hasOwn(context.ui.materials,d.label)).length;
    return `${r.requiresConfirmation?'<div class="notice warning">Một số thuộc tính cần kiểm tra thêm. Hãy đối chiếu ảnh trước khi làm theo gợi ý.</div>':''}<div class="result-layout"><div><div class="result-photo"><img data-result-image src="${context.ui.imageUrl(r.annotatedUrl || r.cloudinaryUrl)}" alt="Vị trí rác trong ảnh"/><div class="photo-caption"><span>Lượt quét #${r.id}</span><div class="image-toggle"><button class="btn ghost small active" data-image="${context.ui.imageUrl(r.annotatedUrl || r.cloudinaryUrl)}">Nhận diện</button><button class="btn ghost small" data-image="${context.ui.imageUrl(r.cloudinaryUrl)}">Ảnh gốc</button></div></div></div><p class="small muted">Các phần trăm là điểm tin cậy của từng dự đoán. Đây không phải độ chính xác của mô hình trên tập kiểm thử.</p></div><div><div class="panel"><div class="panel-head"><h2>Tổng quan kết quả</h2>${context.ui.statusBadge(r.status)}</div><div class="result-meta"><div><strong>${context.ui.number(r.count)}</strong><span>Vật thể rác được phát hiện</span></div><div><strong>${knownCount} / ${context.ui.number(r.count)}</strong><span>Vật thể đã có thông tin vật liệu</span></div></div><p class="small muted">${context.ui.date(r.createdAt,true)}</p></div><div class="detection-list">${r.detections.map((d,i)=>detectionMarkup(d,i,r)).join('')}</div></div></div>`;
  }
  function bindResult(target,id,reload,snapshot){
    context.learning.bindHitl(target,id,()=>snapshot);
    target.querySelectorAll('[data-image]').forEach(b=>b.addEventListener('click',()=>{target.querySelector('[data-result-image]').src=b.dataset.image;target.querySelectorAll('[data-image]').forEach(other=>other.classList.toggle('active',other===b));}));
    target.querySelectorAll('[data-attribute-form]').forEach(form=>{
      const sync=()=>{for(const part of ['cap','label']){const presence=form.elements[`${part}Presence`],material=form.elements[`${part}Material`];material.disabled=presence.value!=='present';if(presence.value==='absent')material.value='not_applicable';else if(presence.value==='unknown'||material.value==='not_applicable')material.value='unknown';}};
      form.addEventListener('change',sync);sync();
      form.addEventListener('submit',async event=>{
        event.preventDefault();const button=form.querySelector('button'),error=form.querySelector('[data-attribute-error]');if(button.disabled)return;error.textContent='';
        if(!['true','false'].includes(form.elements.isBottle.value)){error.textContent='Cần xác nhận đây có phải là chai.';return;}
        if(form.elements.isBottle.value==='true'&&!form.elements.verificationBasis.value){error.textContent='Cần chọn căn cứ xác nhận vật liệu.';return;}
        const trainingConsent=Boolean(form.elements.trainingConsent?.checked),regionsCorrect=Boolean(form.elements.regionsCorrect?.checked);
        if(trainingConsent&&(form.elements.isBottle.value!=='true'||!regionsCorrect)){error.textContent='Cần xác nhận đây là chai và kiểm tra các khung vùng đúng để đóng góp dữ liệu học.';return;}
        const attributes=Object.fromEntries(Object.keys(names).map(key=>[key,form.elements[key].value]));button.disabled=true;
        try{await context.runtime.api(`/scans/${id}/attributes/${form.dataset.attributeForm}`,{method:'PATCH',body:JSON.stringify({isBottle:form.elements.isBottle.value==='true',attributes,verificationBasis:form.elements.verificationBasis.value,trainingConsent,regionsCorrect})});await reload();context.ui.toast(trainingConsent?'Đã lưu xác nhận và gửi nhãn đủ điều kiện vào hàng đợi duyệt. Mô hình chưa được huấn luyện lại.':'Đã lưu xác nhận cho lượt quét.');}catch(e){error.textContent=e.message;button.disabled=false;}
      });
    });
    target.querySelector('[data-retry]')?.addEventListener('click',async e=>{const b=e.currentTarget;b.disabled=true;try{await context.runtime.api(`/scans/${id}/retry`,{method:'POST'});await reload();}catch(error){context.ui.toast(error.message);b.disabled=false;}});
  }
  function componentStatistics(s){if(!s.totalComponents)return '';return `<section class="panel component-statistics"><h2>Vật liệu bộ phận trong dữ liệu cũ</h2><p>${context.ui.number(s.totalComponents)} bộ phận, không cộng vào số chai.</p>${context.statistics.materialBars(s.componentMaterials || [])}</section>`;}
  async function resultPage(){
    const newScanAction=context.runtime.admin?'':`<a class="btn primary" data-new-scan href="${context.runtime.pageUrl('index.html')}">${context.ui.icon('scan')} Quét ảnh mới</a>`;
    context.ui.shell(`${context.ui.heading('KẾT QUẢ NHẬN DIỆN','Nhận diện rác và phân tích chai','Phân loại vật liệu rác, xác nhận chai và kiểm tra thông tin thân, nắp, nhãn.',newScanAction)}<div id="result">${context.ui.loading()}</div>`);
    const id=new context.window.URLSearchParams(context.window.location.search).get('id'),target=context.window.document.querySelector('#result');
    if(!/^\d+$/.test(id || '')){target.innerHTML=context.ui.empty('Chưa có kết quả để hiển thị','Chọn một ảnh hoặc mở lượt quét từ lịch sử.');return;}
    const load=async()=>{target.innerHTML=context.ui.loading();try{const r=await context.runtime.api(`/scans/${id}`);target.innerHTML=resultMarkup(r);bindResult(target,id,load,r);}catch(e){context.ui.showError(target,e,load);}};await load();
  }
  async function detailDialog(id){
    context.window.document.querySelector('#detail-dialog')?.remove();const dialog=context.window.document.createElement('dialog');dialog.id='detail-dialog';dialog.setAttribute('aria-labelledby','detail-title');
    dialog.innerHTML=`<div class="dialog-head"><h2 id="detail-title">Chi tiết lượt quét #${id}</h2><button class="btn ghost" data-close aria-label="Đóng">${context.ui.icon('close')}</button></div><div id="dialog-content">${context.ui.loading()}</div>`;
    context.window.document.body.append(dialog);dialog.querySelector('[data-close]').onclick=()=>dialog.close();dialog.showModal();const target=dialog.querySelector('#dialog-content');
    const load=async()=>{try{const r=await context.runtime.api(`/scans/${id}`);target.innerHTML=resultMarkup(r,true);bindResult(target,id,load,r);}catch(e){context.ui.showError(target,e,load);}};await load();
  }
  function bindDetails(target){target.querySelectorAll('[data-detail]').forEach(b=>b.addEventListener('click',()=>detailDialog(b.dataset.detail)));}
  return {bindDetails,componentStatistics,resultPage};
}
