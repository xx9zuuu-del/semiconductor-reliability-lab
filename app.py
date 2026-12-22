import argparse,json,os,threading,webbrowser,shutil
from pathlib import Path
from datetime import datetime
from urllib.parse import quote
from flask import Flask,request,jsonify,Response
from store import database,preview,import_group,import_groups,listing,get,edit,backup,now,uid,check,identifiers,remove_record
from engine import analyze,candidates
from report import export, render_workbook
from distribution import catalog, save_profile, curves, distribution_tabs
from comparison import comparison,trial_metrics
from scenarios import KINDS,scenario_kind
from qual_report import qual_load, save_draft, generate_report, delete_qual_report
from batch_report import export_batch

ROOT=Path(__file__).resolve().parent
app=Flask(__name__,static_folder='web',static_url_path='/web')
app.config.update(MAX_CONTENT_LENGTH=64*1024*1024,DB=ROOT/'local'/'lab.sqlite',JSON_AS_ASCII=False)
lock=threading.Lock()


@app.before_request
def local():
    if request.host.split(':')[0] not in ('localhost','127.0.0.1'):return '仅本机可用',403
    if request.method=='POST' and request.headers.get('X-Lab')!='1':return '请从本地页面操作',403


@app.after_request
def headers(r):
    r.headers['X-Content-Type-Options']='nosniff'
    r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    r.headers['Cache-Control']='no-store'
    return r


@app.route('/')
def index():return app.send_static_file('index.html')


def report_history(db,gid):
    rows=db.execute('SELECT id,v,stamp FROM reports WHERE gid=? ORDER BY stamp DESC,rowid DESC',(gid,))
    return [dict(r) for r in rows]


@app.route('/api/<op>',methods=['POST'])
def api(op):
    try:
        with lock:
            with database(app.config['DB']) as db:
                if op in ('preview','import','import-batch'):
                    files=[(f.filename,f.read()) for f in request.files.getlist('files')]
                    parts,errors=preview(db,files)
                    if op=='preview':return jsonify(parts=parts,errors=errors)
                    cfg=json.loads(request.form['config'])
                    if op=='import-batch':
                        saved=import_groups(db,parts,files,cfg.get('groups'))
                        return jsonify(groups=[dict(id=g['id'],v=g['v']) for g in saved])
                    g=import_group(db,parts,files,cfg)
                    return jsonify(id=g['id'],v=g['v'])
                c=request.get_json() or {}
                if op=='distribution':
                    return jsonify(catalog(db,c.get('model')))
                if op=='model-profile':
                    return jsonify(save_profile(db,c))
                if op=='fit':
                    return jsonify(curves=curves(db,c['curves'],c['unit']))
                if op=='distribution-xlsx':
                    blob=render_workbook(distribution_tabs(db,c))
                    return Response(blob,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                                    headers={'Content-Disposition':'attachment; filename=distribution.xlsx'})
                if op=='batch-report':
                    blob,filename=export_batch(db,c.get('items') or [])
                    return Response(blob,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                                    headers={'Content-Disposition':"attachment; filename=batch-summary.xlsx; filename*=UTF-8''"+quote(filename)})
                if op=='list':
                    out=[]
                    for g in listing(db):
                        a=analyze(g,summary=True)
                        out.append({**{k:g[k] for k in ['v','id','model','batch','status','task','group']},
                            'kind':scenario_kind(g),'stats':[dict((k,v) for k,v in s.items() if k!='trends') for s in a['stats']],
                            'params':list(set(p['param'] for p in a['params'])),'ids':a['ids'],'bad':list(a['first']),
                            'metrics':trial_metrics(a),'failures':sum(t['fail'] for t in a['matrix']),
                            'results':sorted(set([a['conclusion']]+a['specs']))})
                    return jsonify(groups=out,db=Path(app.config['DB']).name)
                if op=='backup':
                    path=Path(app.config['DB'])
                    dst=path.parent/'backups'/(path.stem+'-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uid()[:4]+'.sqlite')
                    dst.parent.mkdir(exist_ok=True)
                    backup(path,dst)
                    return jsonify(path=str(dst))
                if op=='qual-load':
                    return jsonify(qual_load(db,c.get('model')))
                if op=='qual-save':
                    save_draft(db,c.get('model'),c.get('draft'))
                    return jsonify(qual_load(db,c.get('model')))
                if op=='qual-generate':
                    return jsonify(generate_report(db,c.get('model')))
                if op=='qual-delete':
                    return jsonify(delete_qual_report(db,c.get('model'),c.get('id'),c.get('confirm')))
                gid=c['id']
                if op=='delete':return jsonify(remove_record(db,gid,c))
                if op=='edit':
                    g=edit(db,gid,c)
                    return jsonify(v=g['v'])
                g=get(db,gid)
                if op=='load':
                    a=analyze(g,c.get('base',0),c.get('end'))
                    initial=identifiers(g['nodes'][0])
                    for n in g['nodes']:
                        n['candidates']=candidates(initial,identifiers(n))
                    history=[dict(r) for r in db.execute('SELECT stamp,v,action,reason FROM versions WHERE gid=? ORDER BY v DESC',(gid,))]
                    reports=report_history(db,gid)
                    return jsonify(g=g,a=a,kind=scenario_kind(g),history=history,reports=reports,comparison=comparison(g,a))
                if op=='report':
                    check(g['v']==c['v'],'请刷新到最新版本再导出')
                    rid='R-'+uid()[:10];stamp=now()
                    view=c.get('view','auto')
                    check(view in (*KINDS,'pair'),'报告类型无效')
                    blob=export(g,c['base'],c['end'],rid,stamp,c.get('focus'),'full' if c.get('full') else 'compact',
                                view=view,ref=c.get('ref','adj'),pct=bool(c.get('pct')))
                    db.execute('INSERT INTO reports VALUES(?,?,?,?,?)',(rid,gid,g['v'],stamp,blob))
                    return jsonify(url='/report/'+rid,reports=report_history(db,gid))
                raise ValueError('操作不存在')
    except Exception as exc:
        app.logger.exception('操作未完成')
        return jsonify(error=str(exc) or '信息不完整，请复核'),400


@app.route('/report/<rid>')
def download(rid):
    with database(app.config['DB']) as db:
        row=db.execute('SELECT content FROM reports WHERE id=?',(rid,)).fetchone()
        if not row:return '未找到报告',404
        return Response(row[0],mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition':f'attachment; filename="{rid}.xlsx"'})


@app.route('/qual-report/<rid>')
def qual_download(rid):
    with database(app.config['DB']) as db:
        row=db.execute('SELECT content,model,stamp FROM qual_reports WHERE id=?',(rid,)).fetchone()
        if not row:return '未找到报告',404
        name=f"{row['model']}-可靠性测试报告-{str(row['stamp'])[:10]}.docx"
        return Response(row['content'],mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                        headers={'Content-Disposition':f"attachment; filename=qual-report-{rid}.docx; filename*=UTF-8''{quote(name)}"})


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--db',type=Path,default=app.config['DB'])
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--open',action='store_true')
    parser.add_argument('--restore',type=Path)
    args=parser.parse_args()
    app.config['DB']=args.db.resolve()
    if args.restore:
        args.db.parent.mkdir(parents=True,exist_ok=True)
        backup(args.restore,args.db)
        print('已校验并恢复到新库',args.db.resolve())
    else:
        if args.open:threading.Timer(1,lambda:webbrowser.open('http://127.0.0.1:'+str(args.port))).start()
        app.run(host='127.0.0.1',port=args.port,debug=False,threaded=True)
