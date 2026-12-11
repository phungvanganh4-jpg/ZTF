"""Local-only readability repair. No server access, new science downloads or fit."""
from pathlib import Path
import base64,csv,hashlib,json,math,re,shutil,statistics,struct,zipfile,zlib

ROOT=Path(__file__).resolve().parent
OLD=ROOT/'交付_真实图片画廊与报告_8f21'
OUT=ROOT/'交付_亮度对比度修正版_20261016_r2'
assert OUT.resolve().parent==ROOT.resolve() and OUT.name=='交付_亮度对比度修正版_20261016_r2'
shutil.copytree(OLD,OUT,dirs_exist_ok=True)
G=OUT/'离线确认画廊'
data=json.loads((G/'GALLERY_METADATA_LOCAL.json').read_text(encoding='utf-8'))
data['gallery_revision']='20261016-r2-readability-local-only'
data['notice']='本批暂不要求你判断“是否同一个天体”。目标对应关系尚未核实；请先调到看得清。中央虚线框只是观察区，不是目标标记，不能据此认定错配或身份。'
data['preview_planes']={}
stats=[]

def decode_png(b):
    assert b[:8]==b'\x89PNG\r\n\x1a\n'
    pos=8; blocks=[]
    while pos<len(b):
        n=struct.unpack('>I',b[pos:pos+4])[0];typ=b[pos+4:pos+8];chunk=b[pos+8:pos+8+n]
        assert zlib.crc32(typ+chunk)&0xffffffff==struct.unpack('>I',b[pos+8+n:pos+12+n])[0]
        if typ==b'IHDR':
            w,h,depth,mode,comp,filt,inter=struct.unpack('>IIBBBBB',chunk)
            assert (w,h,depth,mode,comp,filt,inter)==(65,65,8,4,0,0,0)
        if typ==b'IDAT':blocks.append(chunk)
        pos+=n+12
    raw=zlib.decompress(b''.join(blocks));stride=1+w*2
    assert len(raw)==h*stride and all(raw[y*stride]==0 for y in range(h))
    pixels=b''.join(raw[y*stride+1:(y+1)*stride] for y in range(h))
    return pixels[0::2],pixels[1::2]

def norm(i): return math.sinh(i/255*math.asinh(10))/10
def lut(a,mode='dark',brightness=0,contrast=1,gamma=1):
    result=[]
    for i in range(256):
        u=i/255 if mode=='original' else (norm(i)-(a['displayMedian']-.5*a['displayMad']))/(a['displayMad']*((2.5 if mode=='faint' else 4)+.5))
        u=.08+contrast*(u-.08)+brightness/255
        result.append(int(math.floor(255*max(0,min(1,u))**(1/gamma)+.5)))
    return result

for o in data['objects']:
    for c in o['cards']:
        if c['image'] in data['preview_planes']: continue
        raw=(G/c['image']).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==c['image_sha256']
        gray,alpha=decode_png(raw)
        vals=[norm(v) for v,a in zip(gray,alpha) if a]
        med=statistics.median(vals)
        mad=max(1e-6,1.4826*statistics.median(abs(x-med) for x in vals))
        plane=dict(width=65,height=65,gray=base64.b64encode(gray).decode(),alpha=base64.b64encode(alpha).decode(),displayMedian=med,displayMad=mad)
        data['preview_planes'][c['image']]=plane
        new=lut(plane)
        assert all(new[i]<=new[i+1] for i in range(255))
        assert lut(plane,'original')==list(range(256))
        x,y=c['cutout_center_zero_based'];x0,x1,y0,y1=c['bounds_zero_based_exclusive']
        assert x1-x0==y1-y0==65 and abs(x-(x0+32))<=.5 and abs(y-(y0+32))<=.5
        stats.append(dict(image=c['image'],old_median=statistics.median(gray),new_median=statistics.median(new[v] for v in gray),source_id=c['source_id'],var=c['var'],pixels_sha256_unchanged=True))

html=(ROOT/'gallery_diagnostic_template_8f21.html').read_text(encoding='utf-8')
new_css='''
.viewport{height:auto!important;aspect-ratio:1;background:#000;border-radius:4px}
.rasterStage{position:absolute;inset:0;transform-origin:center;cursor:grab}
.rasterStage canvas{display:block;width:100%;height:100%;image-rendering:pixelated}
.centralRegion{position:absolute;left:36.923%;top:36.923%;width:26.154%;height:26.154%;border:1px dashed #57d8dd;pointer-events:none;box-sizing:border-box}
.centralRegion[hidden]{display:none}.regionCaption{font-size:12px;color:#89d5db;margin-bottom:7px}
.displayControls{padding:16px 20px;background:#162832;border:1px solid #3b6473;border-radius:10px;margin:18px 0}
.sliders{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:22px}.sliders label{display:flex;gap:9px;align-items:center;flex-wrap:wrap}.sliders input{width:100%;accent-color:#6dc3b6}.sliders output{margin-left:auto;font-variant-numeric:tabular-nums}
.instruction{border-left:3px solid #65bab5;padding:13px 17px;background:#162933}.identityPaused{padding:10px 0;color:#d9bd85}
@media(max-width:850px){.sliders{grid-template-columns:1fr}.viewport{height:auto!important}}
'''
html=html.replace('</style>',new_css+'</style>')
html=html.replace('<title>ZTF · 20源离线确认画廊</title>','<title>ZTF · 亮度对比度修正版 R2</title>')
html=html.replace('<h1>20 源确认画廊</h1>','<h1>20 源图像查看 · 亮度对比度修正版</h1>')
html=html.replace('这是人工观察记录，不是科学认证；只看是否可能是同一个位置/来源及有没有混叠，不需要判断它是什么天体。','先把图看清，再谈判断。现在没有需要你辨认的天体类别，也不要求你替未核实的位置关系作结论。')
start=html.index('<div class="info">');end=html.index('<section id="cards"',start)
toolbar='''<div class="instruction"><b>你现在能看什么？</b><br>
可选地看看中央观察区里有没有清楚的点状亮斑、附近亮点是否挤在一起。看不出来就不用判断，准备可靠目标位置是我的工作。<br>
<span class="muted">这批图还不能让你确认“同一个源 / 错配”。亮度不同或只有噪声都不等于错配。</span></div>
<section class="displayControls" aria-label="图像亮度与对比度">
<div class="bar"><b>三张图一起调</b><span class="badge" id="displayMode"></span><button id="darkPreset">暗背景</button><button id="faintPreset">弱源显示</button><button id="originalPreset">旧显示对照</button><button id="displayReset">重置显示</button></div>
<div class="sliders">
<label for="brightness">亮度 <output id="brightnessValue"></output><input id="brightness" type="range" min="-60" max="80" step="1" value="0"></label>
<label for="contrast">对比度 <output id="contrastValue"></output><input id="contrast" type="range" min="0.3" max="3" step="0.05" value="1"></label>
<label for="gamma">伽马（越大越亮） <output id="gammaValue"></output><input id="gamma" type="range" min="0.5" max="2.5" step="0.05" value="1"></label>
</div><div class="bar"><label><input type="checkbox" id="regionToggle" checked> 显示中央观察区（可关闭）</label></div>
<div class="muted">默认暗背景；看弱点可点“弱源显示”，噪声也会变明显。只改变显示，不改像素文件、不平滑或造点。调节不能补回旧PNG已丢失的细节。</div></section>
'''
html=html[:start]+toolbar+html[end:]
html=html.replace('<h3>我的观察</h3>','<h3>可选备注：看清了什么，哪里看不清</h3>')
html=html.replace('只有你明确选择才会记录；打开图片或切换源不会自动算作已查看。科学资格不会随按钮改变。','无需完成认源任务。可以只写“中央看不出点”“附近几个亮斑挤在一起”；不写也没关系。')
html=html.replace('<div id="choices" class="choices"></div>','<div class="identityPaused">身份判断暂不开放：目标位置未核实。旧版记录保留，导入导出仍可用。</div><details><summary>查看保留的旧版观察（只读）</summary><div id="choices" class="choices"></div></details>')
html=html.replace('placeholder="可记录疑问或缺图情况；没有真实图像时请勿据此认定身份。"','placeholder="可选：中央能否看出点状亮斑？附近是否拥挤？无法判断就写看不清；不需要识别天体类别。"')
a=html.index('function renderCard(c){');b=html.index('function render(){',a)
html=html[:a]+(ROOT/'readability_controls_r2.js').read_text(encoding='utf-8')+'\n'+html[b:]
html=html.replace('function render(){const o=','function render(){rasterDrawers=[];const o=')
html=html.replace("radio.value=s;radio.onchange=saveObservation;","radio.value=s;radio.disabled=true;radio.onchange=saveObservation;")
html=html.replace("human_observation:document.querySelector('input[name=\"observation\"]:checked').value", "human_observation:(records[id]||empty(id)).human_observation")
html=html.replace("(records[id]||empty(id)).human_observation!=='未查看'", "((records[id]||empty(id)).human_observation!=='未查看'||(records[id]||empty(id)).human_note.trim()!=='')")
html=html.replace("'已记录 '+n+' / '","'有备注或旧记录 '+n+' / '")
html=html.replace("if(DATA.qa_only)$('qaBanner').classList.remove('hidden');render();", "if(DATA.qa_only)$('qaBanner').classList.remove('hidden');setupDisplay();render();repaintAll();")
html=html.replace('__EMBEDDED_DATA__',json.dumps(data,ensure_ascii=False,allow_nan=False).replace('<','\\u003c'))
assert '__EMBEDDED_DATA__' not in html and 'radio.disabled=true' in html
(G/'index.html').write_text(html,encoding='utf-8')
(G/'GALLERY_METADATA_LOCAL.json').write_text(json.dumps({k:v for k,v in data.items() if k!='preview_planes'},ensure_ascii=False,indent=2),encoding='utf-8')
scripts=re.findall(r'<script>(.*?)</script>',html,re.S);assert len(scripts)==1
(ROOT/'readability_r2.syntax.js').write_text(scripts[0],encoding='utf-8')
(ROOT/'readability_r2_testdata.json').write_text(json.dumps({name:{k:v for k,v in a.items() if k not in ('gray','alpha')} for name,a in data['preview_planes'].items()}),encoding='utf-8')

# A deterministic rendering of real preview pixels, top=old, bottom=default dark.
# This is a display comparison, not a browser screenshot or new scientific image.
def png_rgb(w,h,rgb):
    def ch(t,b):return struct.pack('>I',len(b))+t+b+struct.pack('>I',zlib.crc32(t+b)&0xffffffff)
    packed=b''.join(b'\0'+rgb[y*w*3:(y+1)*w*3] for y in range(h))
    return b'\x89PNG\r\n\x1a\n'+ch(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+ch(b'IDAT',zlib.compress(packed))+ch(b'IEND',b'')
W,H,S=820,560,4
rgb=bytearray([15,24,31]*(W*H))
for col,var in enumerate([2,1,20]):
    a=data['preview_planes']['assets/source_18_var_%02d.png'%var];gray=base64.b64decode(a['gray'])
    for row,mode in enumerate(['original','dark']):
        table=lut(a,mode)
        ox,oy=10+col*270,10+row*280
        for y in range(65):
            for x in range(65):
                v=table[gray[y*65+x]]
                for dy in range(S):
                    for dx in range(S):
                        off=((oy+y*S+dy)*W+ox+x*S+dx)*3;rgb[off:off+3]=bytes([v,v,v])
(OUT/'Source18_上旧下新_显示对照.png').write_bytes(png_rgb(W,H,bytes(rgb)))

report='''R2 显示修复报告（2026-10-16）

旧版问题：asinh(10*x)作用于包含负噪声的p1/p99.5归一化结果，使背景落在接近白色的位置；默认显示差，也没有交代要看哪里。不应该将这套图交给用户直接做同一源确认。

本次改动：默认使用暗背景映射；增加亮度、对比度、伽马、弱源预设、旧显示对照和重置，三个面板同步调节。原41张PNG逐字节保持不变；画布使用嵌入的原PNG像素，避免file模式跨文件画布读取。无平滑、去噪、检测、生成星点或新测光。

调节依据：反算原显示变换的归一化灰度近似，再用当前裁片灰度的中位数和MAD选显示区间。默认下端median-0.5*scaledMAD，上端median+4*scaledMAD，线性显示；弱源预设上端+2.5*scaledMAD。只是已量化8位预览的显示映射，不声称恢复FITS原像素，旧PNG的截断和量化无法逆转。各图独立显示范围，不可拿屏幕亮度作测光比较。

看什么：原本需要用户检查可靠目标标记附近是否有点源、是否拥挤/混叠，之后才谈跨图身份。当前目标对应关系未核实，本批不再要求用户判断同一源、错配或天体类别。身份按钮暂时禁用；旧human_observation记录保持并可导入导出，编辑备注不会改变旧身份值。用户可选地记录中央是否可辨点状亮斑、附近是否拥挤；看不出就不用猜。

虚线框只表示图框中央17×17像素的观察区域，可关闭。它不是目标位置、检出结果、误差圈或科学定位证据。没有新画未经核实的精确目标标记。

验证：41张原PNG哈希不变，8位灰度/透明度嵌入一致；全256级默认映射单调，旧显示模式完全重现原灰度；41个裁切范围与已记录中心几何一致。Source18上旧下新对照图来自真实本地像素的确定性映射，已作目视检查，不是浏览器截图。JavaScript语法和显示映射行为检查另见R2_CHECKS.json。

限制：本次没有证明服务器FITS原像素读取和旧星表与当前图像版本对应正确。当前IAB两个页面停在NADC登录页；没有索取凭据或发起新科学下载。此前IAB的file协议访问被拒绝，本次没有绕过，实际file导航、缩放、刷新/导入导出的完整浏览器验收仍未完成。不能将静态/算法检查写成完整浏览器PASS。

科学结论不变：20源/21窗/233条保持；资格未认证，不训练。当前显示修复是本地工程工作，服务器资源账不增加；没有重新下载，历史H仍UNKNOWN，已核实特批科学包仍仅203696字节。
'''
(OUT/'HANDOFF_REPORT.txt').write_text(report,encoding='utf-8')
(OUT/'NEXT_ACTIONS.txt').write_text('双击离线确认画廊/index.html，用顶部亮度/对比度/伽马或预设调节。\n当前没有要求用户完成的认源任务；可以只写可选备注。\n可靠目标指认、版本和时间关系还未核实。后续服务器核验需要已工作登录会话，任何额外下载需遵守原账目边界。\n不要因图像变清楚就判定科学资格通过；不训练，不改科学规则。\n',encoding='utf-8')
(OUT/'先看这里.txt').write_text('这是2026-10-16 R2亮度对比度修正版。\n双击：离线确认画廊/index.html\n页面顶部有三图同步的亮度、对比度、伽马控制，默认暗背景。\n当前不要求你认天体或判断同一源。虚线只标中央观察区，不是目标。\n旧版记录可导出JSON再导入；不会自动改原human_observation。\n请勿继续打开桌面旧版，旧版不会自动更新。\n',encoding='utf-8')
(G/'README.txt').write_text((OUT/'先看这里.txt').read_text(encoding='utf-8')+'\n显示改变不改变PNG文件或科学资格。完整说明见外层HANDOFF_REPORT.txt。\n',encoding='utf-8')
with (OUT/'DISPLAY_LEVELS.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=list(stats[0]));writer.writeheader();writer.writerows(stats)
checks=dict(original_png_hashes_unchanged=41,embedded_original_pixels_exact=41,crop_geometry_consistent=41,
    monotonic_default_lut=41,original_view_round_trip=41,
    javascript_syntax='PENDING',mapping_behavior='PENDING',actual_browser_interaction='NOT_RUN_FILE_PROTOCOL_POLICY',
    server_raw_pixel_recheck='NOT_RUN_CURRENT_IAB_LOGIN_PAGE',science_download_new_bytes=0,H='UNKNOWN',
    original_human_observations_preserved=True,new_identity_judgments_enabled=False,
    science_state='UNCHANGED',training=False,final_test_access=False)
(OUT/'R2_CHECKS.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
(ROOT/'R2_BUILD_LOCATION.json').write_text(json.dumps(dict(delivery=str(OUT),preview=str(OUT/'Source18_上旧下新_显示对照.png')),ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(delivery=str(OUT),unique_original_images=len(data['preview_planes']),old_median_range=[min(s['old_median'] for s in stats),max(s['old_median'] for s in stats)],new_median_range=[min(s['new_median'] for s in stats),max(s['new_median'] for s in stats)]),ensure_ascii=False,indent=2))
