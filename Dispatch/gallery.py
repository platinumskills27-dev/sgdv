from html import escape


def gallery(airport, docs):
    name = {"ZBAA": "北京首都", "ZHEC": "鄂州花湖"}[airport]
    tiles = []
    for r in docs:
        d = f"{r['n']:04d}"
        labels = (
            " · ".join(escape(x) for x in r["labels"] if x != "UNKNOWN") or "机型待确认"
        )
        fields = f"{escape(r['batch'])} / {escape(r['id'] or '单例')}"
        if r.get("calibration_mode") == "manual":
            fields += " · 人工标定候选，未核准"
        tiles.append(f"""<article>
        <a href="{d}/result.mp4" class="film"><img loading="lazy" width="480" height="270" src="{d}/cover.jpg" alt="播放 {escape(r["stand"])} 机位录像"><b>▶　{r["frames"] / r["fps"]:.1f} 秒</b></a>
        <div><small>#{r["ordinal"]:03d}　{fields}</small><h2>{escape(r["stand"])}　<span>{labels}</span></h2>
        <p>飞机检出 {r["plane"]} / {r["cycles"]}　鼻轮三维框 {r["gear"]} / {r["cycles"]}</p>
        <footer><a href="{d}/calibration.json">标定</a><a href="{d}/results.jsonl">识别记录</a><a href="{d}/summary.json">校验摘要</a></footer></div>
        </article>""")
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{name} · VDGS 录像</title><style>
    *{{box-sizing:border-box}}body{{margin:auto;max-width:1550px;background:#0d141d;color:#eff6fc;padding:4vw;font:16px/1.6 system-ui,sans-serif}}
    h1{{font-size:clamp(24px,3vw,44px);margin:12px 0 0}}p,small,span{{color:#b0c2d1}}header{{border-top:3px solid #60dccb;padding-top:22px}}
    input{{width:min(100%,480px);padding:14px 18px;border:1px solid #3f546a;border-radius:7px;background:#101e2b;color:white;font-size:16px}}
    main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(350px,100%),1fr));gap:24px;margin-top:26px}}
    article{{border:1px solid #2c4153;background:#142130;border-radius:12px;overflow:hidden}}article div{{padding:16px 20px}}
    .film{{display:block;position:relative}}b{{position:absolute;right:10px;bottom:10px;padding:3px 10px;background:#00101eef;border-radius:5px;font-size:13px}}
    img{{display:block;width:100%;height:auto}}a{{color:#60dccb;text-decoration:none}}a:hover{{text-decoration:underline}}
    h2{{font-size:21px;margin:.25em 0}}span,p,footer{{font-size:14px}}footer{{display:flex;gap:20px;padding:12px 0 0;border-top:1px solid #354455}}
    </style><header><small>VDGS　/　{airport}　/　2026.12.25</small><h1>{name} · 进位回放</h1>
    <p>仅供离线仿真。机型取自识别记录，检出周期数不代表识别准确率。未核验的引导信息不能用于现场。</p>
    <input id="q" type="search" aria-label="检索录像" placeholder="搜索机位、批次、机型或出片序号">　<small id="count">{len(docs)} 段</small></header>
    <main>{"".join(tiles)}</main>
    <script>document.getElementById('q').oninput=function(){{let n=0;for(let a of document.querySelectorAll('article')){{a.hidden=!a.textContent.toLowerCase().includes(this.value.trim().toLowerCase());if(!a.hidden)n++}}document.getElementById('count').textContent=n+' 段'}}</script>
    </html>""".encode()
