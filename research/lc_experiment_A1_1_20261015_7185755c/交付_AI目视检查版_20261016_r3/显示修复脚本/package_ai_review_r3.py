"""Integrate requested multimodal agent review; no human or science state changes."""
from pathlib import Path
from collections import Counter
import csv,hashlib,json,re,shutil,zipfile

ROOT=Path(__file__).resolve().parent
REVIEW=ROOT/'ai_visual_review_20261016_9c32'
OLD=ROOT/'交付_亮度对比度修正版_20261016_r2'
OUT=ROOT/'交付_AI目视检查版_20261016_r3'
assert not OUT.exists();shutil.copytree(OLD,OUT)
index=json.loads((REVIEW/'MONTAGE_INDEX.json').read_text(encoding='utf-8'))
idx={r['source_id']:r for r in index}
allrecords=[];viewed=[];reviewers=[]
for name in ['reviewer_a.json','reviewer_b.json']:
    d=json.loads((REVIEW/name).read_text(encoding='utf-8'))
    assert len(d['records'])==10
    assert sorted(r['source_id'] for r in d['records'])==sorted(d['scope_source_ids'])
    assert len(d['images_actually_viewed'])==10
    for r in d['records']:
        assert set(f['var'] for f in r['frames'])==set(idx[r['source_id']]['vars_left_to_right'])
        assert r['identity_verified'] is False
        assert r['scientific_status']=='UNCHANGED_NOT_ASSESSED_BY_VISUAL_REVIEW'
        assert 'human_observation' not in r
        r['reviewer']=d['reviewer'];allrecords.append(r)
    for s in d['images_actually_viewed']:
        f=Path(s);assert f.is_file();viewed.append(str(f.resolve()))
    reviewers.append(dict(name=d['reviewer'],source_ids=d['scope_source_ids'],record_file=name))
assert len(allrecords)==20 and set(r['source_id'] for r in allrecords)==set(range(20))
assert len(set(viewed))==20 and set(viewed)==set(str(Path(r['montage']).resolve()) for r in index)
order={r['source_id']:i for i,r in enumerate(index)}
allrecords.sort(key=lambda r:order[r['source_id']])
frames=[f for r in allrecords for f in r['frames']];assert len(frames)==41
parent=json.loads((REVIEW/'parent_spotcheck.json').read_text(encoding='utf-8'))
assert len(parent['records'])==7
readable=Counter(r['overall_readability'] for r in allrecords)
central=Counter(f['central_feature'] for f in frames)
summary=dict(sources_reviewed=20,unique_original_images_reviewed=41,subagents=2,
    agent_review_mode='two disjoint groups of 10 sources; not two independent reviews of all sources',
    parent_sources_spotchecked=[r['source_id'] for r in parent['records']],
    central_patch_frame_counts=dict(central),readability_source_counts=dict(readable),
    flat_boundary_frames=sum(f['flat_boundary_visible'] is True for f in frames),
    flat_boundary_source_ids=[r['source_id'] for r in allrecords if any(f['flat_boundary_visible'] is True for f in r['frames'])],
    boundary_near_central_patch_frames=sum(f['boundary_proximity_to_central_patch']=='near' for f in frames),
    new_human_judgments=0,new_identity_acceptances=0,science_status='UNCHANGED',new_science_download_bytes=0,H='UNKNOWN')
bundle=dict(schema='ztf-ai-visual-review-v1',date='2026-10-16',review_type='AI_VISUAL_DESCRIPTION_NOT_HUMAN_CONFIRMATION',
    input='Already authorized local 41 grayscale PNG cutouts; each montage has original/dark/faint renderings of the same frame.',
    scope_limits=['No certified target marker, product version binding, registration or real time order.',
                  'Image coordinates refer to the displayed cutout only, not certified sky/source identity.',
                  'Flat boundary appearance is not confirmed no-coverage or zero-weight without original pixels/weights.',
                  'Confidence describes visibility of appearance, not astrophysical class or identity.',
                  'Readability bins are AI reviewer descriptions, not a scientific acceptance rule.'],
    reviewers=reviewers,summary=summary,records=allrecords)
(REVIEW/'AI_VISUAL_REVIEW.json').write_text(json.dumps(bundle,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copytree(REVIEW,OUT/'AI目视检查')
shutil.copy2(OLD/'HANDOFF_REPORT.txt',OUT/'AI目视检查/此前显示修复报告.txt')
labels={'usable_for_limited_visual_description':'可做有限外观描述','poor':'可读性差','uncertain':'不确定'}
feature={'visible_compact_patch':'可见紧致亮斑','weak_patch':'弱亮斑候选','not_discernible':'未辨认出中央亮斑','uncertain':'中央外观不确定'}
with (OUT/'AI逐源汇总.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f);w.writerow(['source_id','AI可读性描述_非科学资格','独立图片数','平坦边界图片数','中央外观逐图','AI跨图描述','后续工程建议','科学状态'])
    for r in allrecords:
        w.writerow([r['source_id'],labels[r['overall_readability']],len(r['frames']),sum(f['flat_boundary_visible'] is True for f in r['frames']),
                    '；'.join('var %s: %s'%(f['var'],feature[f['central_feature']]) for f in r['frames']),r['cross_frame_description'],r['engineering_followup'],'保持原值，AI未认证'])

lines=['AI多模态目视检查汇报（2026-10-16）','',
'已按用户要求调用两个子agent，分别实际查看10个源的拼图，覆盖20源、41张独立真实PNG；主agent另实际抽查18、19、14、8、9、1、11七源。不是仅按像素统计生成文字，也不是两个子agent重复独立审了全部20源。',
'拼图每列是一张独立PNG；三行依次原显示、暗背景、弱源显示，同列三行不是三个历元。没有新下载、训练、拟合或服务器检查。','',
'主要结论：资料准备问题仍是身份确认的阻碍。部分中央紧致亮斑能看见，但大量图有明显平坦区域边界和结构性纹理；部分增强显示变成大片黑白截断。单靠继续调对比度不能完成身份确认。',
'AI可读性描述：13源可做有限外观描述；3源可读性差（1、10、16）；4源不确定（6、8、9、19）。这些是本次AI图像描述分组，不是通过检测阈值或科学资格。',
'逐图中央外观：24/41张可见紧致亮斑，12/41张为弱候选，3/41张不确定，2/41张中央未辨认出亮斑。亮斑外观不等于目标绑定、真实天体或可靠标签。',
'29/41张可见平坦边界样区域，涉及17/20源；14张的边界靠近中央候选。是否属于无覆盖、填充或权重为零仍需原图/权重证据，不能只凭PNG定性。','',
'优先对象：',
'— Source18：var2/1中央亮斑较清楚，var20较弱且下半纹理明显。优先核实var20的有效覆盖与投影，不据亮度差判变光。',
'— Source14：三图可见中央较小亮斑与上方较大亮斑；var1/20底部平坦区域明显。可用于后续位置/覆盖工程复核，不自动通过身份。',
'— Source7、11：中央紧致亮斑相对清楚，可保留作后续定位复核样本；仍有部分帧的边界问题。',
'— Source1、10、16：中央候选受边界或纹理影响较重，暂不要求人工认源。',
'— Source8、9：各仅一个独立图，中央未稳认出亮斑，右侧显眼亮斑不能自动当成目标；不可进行跨图判断。','',
'下一步工程顺序：1. 原叠加图与权重图同一位置的小范围对照，核查平坦区域和有效覆盖；2. 复核旧星表行—实际产品—像素坐标关系；3. 对平坦像素占比较高的裁片修正显示范围估计，避免黑白饱和。上述仅为后续建议，本回合未执行新的服务器工作或下载。涉及新的科学规则仍交回用户决定。','',
'AI与人工记录分离：结果单独写入AI_VISUAL_REVIEW.json及画廊AI面板；没有代填human_observation，没有写入ACCEPTED_LOCAL，没有形成新的训练真值。原科学状态、实际时间与身份缺口均保持。用户无需逐张填表。','',
'以下为20源逐项结果：','']
for r in allrecords:
    lines += ['Source %s — %s'%(r['source_id'],labels[r['overall_readability']]),r['cross_frame_description'],'建议：'+r['engineering_followup'],'']
report='\n'.join(lines)
(OUT/'HANDOFF_REPORT.txt').write_text(report,encoding='utf-8')
(OUT/'AI目视检查汇报.txt').write_text(report,encoding='utf-8')
(OUT/'NEXT_ACTIONS.txt').write_text('本回合AI已完成逐源目视描述，用户无需逐张填写。\n'
 '优先工程复核：有效覆盖/权重与平坦边界；旧星表—产品—像素对应；含大量平坦区域时的显示饱和。\n'
 '这些复核未在本回合执行。当前服务器登录、下载账和原有资源限额继续约束后续行动，不能自行扩大。\n'
 'AI结果不是人工身份确认、标签或训练资格。不训练，不改科学规则。\n',encoding='utf-8')
(OUT/'先看这里.txt').write_text('本包已加入两个子agent的AI目视检查，用户不用再逐个填表。\n'
 '先读：AI目视检查汇报.txt\n逐源表：AI逐源汇总.csv\n可选看图：离线确认画廊/index.html，每个源已附只读AI摘要。\n'
 '全部41张原PNG、原报告证据和详细AI逐帧记录都在本包。AI不是人工确认或科学通过。\n',encoding='utf-8')

g=OUT/'离线确认画廊';html=(g/'index.html').read_text(encoding='utf-8')
match=re.search(r'<script id="dataset" type="application/json">(.*?)</script>',html,re.S)
data=json.loads(match.group(1));before_science={o['source_id']:(o['science_state'],o['physical_identity'],o['label']) for o in data['objects']}
data['gallery_revision']='20261016-r3-ai-visual-review'
data['ai_review']=dict(summary=summary,by_source={str(r['source_id']):r for r in allrecords})
data['notice']='AI已查看全部20源、41张独立小图，你无需逐项填写。下方给出每个源的AI外观描述；目标身份、时间与科学资格仍未确认，AI结果不会写成人工记录。'
html=html[:match.start(1)]+json.dumps(data,ensure_ascii=False,allow_nan=False).replace('<','\\u003c')+html[match.end(1):]
html=html.replace('<title>ZTF · 亮度对比度修正版 R2</title>','<title>ZTF · AI已完成目视检查 R3</title>')
html=html.replace('<h1>20 源图像查看 · 亮度对比度修正版</h1>','<h1>20 源图像查看 · AI已完成目视检查</h1>')
html=html.replace('<div class="instruction">','<section id="aiReview" class="aiReview" aria-label="AI目视检查结果"></section><div class="instruction">',1)
html=html.replace('</style>','.aiReview{padding:18px 20px;background:#172e31;border:1px solid #4d8383;border-radius:10px;margin:16px 0}.aiReview h3{font-size:18px}.aiReview p{margin:8px 0}.aiReview .frameReview{padding:8px 0;border-top:1px solid #365254}</style>',1)
render_ai=r'''
function renderAiReview(o){
 const box=$('aiReview');box.replaceChildren();
 const r=DATA.ai_review.by_source[String(o.source_id)];if(!r)return;
 const labels={usable_for_limited_visual_description:'可做有限外观描述',poor:'可读性差',uncertain:'不确定'};
 const feature={visible_compact_patch:'可见紧致亮斑',weak_patch:'弱亮斑候选',not_discernible:'未辨认出中央亮斑',uncertain:'中央外观不确定'};
 const h=document.createElement('h3');h.textContent='AI已看过 · '+labels[r.overall_readability];box.append(h);
 const scope=document.createElement('div');scope.className='muted';scope.textContent='AI图像描述，不是人工确认或科学资格。你无需逐项填写。';box.append(scope);
 const p=document.createElement('p');p.textContent=r.cross_frame_description;box.append(p);
 const follow=document.createElement('p');follow.textContent='后续工程建议：'+r.engineering_followup;box.append(follow);
 const d=document.createElement('details'),s=document.createElement('summary');s.textContent='展开逐图AI记录';d.append(s);
 for(const f of r.frames){const item=document.createElement('div');item.className='frameReview';
  const title=document.createElement('b');title.textContent='var '+f.var+' · '+feature[f.central_feature];item.append(title);
  for(const text of [f.description,'背景：'+f.background,'邻近结构：'+f.nearby_structure]){const p=document.createElement('p');p.textContent=text;item.append(p)}
  const conf=document.createElement('div');conf.className='muted';conf.textContent='外观判断把握：'+({high:'较高',medium:'中等',low:'较低'}[f.visual_confidence]||f.visual_confidence)+'；不是身份概率。';item.append(conf);d.append(item);
 }box.append(d);
}
'''
needle='function render(){rasterDrawers=[];const o=DATA.objects[cursor];'
assert needle in html
html=html.replace(needle,render_ai+'\n'+needle+'renderAiReview(o);')
(g/'index.html').write_text(html,encoding='utf-8')
(g/'README.txt').write_text((OUT/'先看这里.txt').read_text(encoding='utf-8')+'\n显示控件及人工旧记录导入导出保持；AI为独立只读面板。当前文件校验用外层CHECKSUMS_SHA256.txt。\n',encoding='utf-8')
after_science={o['source_id']:(o['science_state'],o['physical_identity'],o['label']) for o in data['objects']}
assert before_science==after_science
(g/'GALLERY_METADATA_LOCAL.json').write_text(json.dumps({k:v for k,v in data.items() if k!='preview_planes'},ensure_ascii=False,indent=2),encoding='utf-8')
script=re.findall(r'<script>(.*?)</script>',html,re.S);assert len(script)==1
(ROOT/'ai_review_r3.syntax.js').write_text(script[0],encoding='utf-8')
checks=dict(reviewed_sources=20,unique_original_pngs_reviewed=41,agent_montages_confirmed=20,
    source_and_frame_coverage='PASS',parent_spotchecked_sources=7,old_science_fields_unchanged=True,
    human_observation_fields_not_written=True,new_download_bytes=0,server_commands=0,
    javascript_syntax='PENDING',actual_browser_interaction='NOT_RUN_FILE_PROTOCOL_POLICY',
    review_scope='AI description only; no training or scientific acceptance')
(OUT/'AI_REVIEW_CHECKS.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(output=str(OUT),summary=summary),ensure_ascii=False,indent=2))
