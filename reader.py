"""仪器文件只读解析。所有源坐标均从 1 开始。"""
import csv, hashlib, io, json, re, zipfile
from datetime import datetime
from pathlib import Path
from collections import Counter
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter as letter


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def sheets(name, data):
    if name.lower().endswith('.csv'):
        encoding = 'ascii' if data.isascii() else 'utf-8-sig' if data.startswith(b'\xef\xbb\xbf') else 'utf-8'
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            encoding = 'gb18030'
            text = data.decode(encoding)
        reader = csv.reader(io.StringIO(text, newline=''), skipinitialspace=True)
        rows = []
        while True:
            start = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                break
            rows.append((start, [x.strip() for x in row]))
        yield 'CSV', encoding, rows
    elif name.lower().endswith('.xlsx'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(x.file_size for x in z.infolist()) > 60000000:
                raise ValueError('工作簿解压后超过 60 MB，请拆分')
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        for sheet in book:
            if (sheet.max_row or 1)*(sheet.max_column or 1) > 2000000:
                raise ValueError('工作表范围过大，请清理空白格式')
            def cell(c):
                if c.value is None:
                    return ''
                if isinstance(c.value, int) and re.fullmatch('0+', c.number_format or ''):
                    return str(c.value).zfill(len(c.number_format))
                return str(c.value).strip()
            yield sheet.title, 'XLSX', [(i, [cell(c) for c in row]) for i, row in enumerate(sheet.rows, 1)]
        book.close()
    else:
        raise ValueError('请选择 CSV 或 XLSX')


def split_batch(model,iqc=False):
    base,sep,tail=model.rpartition('-')
    # IQC 的六位 I 开头批号在浏览器只传文件名时也要识别。
    if base and sep and (re.fullmatch(r'LTL\d+|\d{4,}|I[A-Z0-9]{5}|[A-Z]{4}\d{6}|\d{6}[A-Z]{2}',tail,re.I)
                         or (iqc and re.fullmatch('[A-Z0-9]{5,}',tail))):
        return base,tail
    return model,''


def hint(path):
    name = Path(path).stem
    short = re.search(r'-(\d{1,2}\.\d{1,2})$', name)
    body = name[:short.start()] if short else name
    m = re.search(r'-(?=静态|高低温|冷热冲击|H3?TRB|IFSM|送测|认证|整机|DRB|single-|sequence-|\d+K整机)', body, re.I)
    model, label = (body[:m.start()], body[m.end():]) if m else (body, '待核实')
    model,batch=split_batch(model,'IQC抽测' in path)
    t = re.search(r'(\d+(?:\.\d+)?)H', label, re.I)
    plan = float(t[1]) if t else 0 if ('前' in label or '静态' in label) else None
    return dict(model=model, batch=batch, label=label, short=short[1] if short else '',
                plan=plan, rest=label[label.index('静置'):] if '静置' in label else '',
                mixed='HTRB,H3TRB' in label.upper())


def value(row, j):
    return row[j] if len(row) > j else ''


def explicit_rules(clues):
    """仅识别包含完整范围、方向、比较符、基准的明确声明。其余原文留给复核。"""
    result=[]
    for line,raw in clues:
        text=raw.strip(' ,').replace('<=','≤').replace('>=','≥')
        m=re.fullmatch(r'([A-Za-z0-9_()]+)\s*相对(初始|前一节点)(增幅|降幅|绝对变化率)\s*([<>≤≥])\s*([0-9]+(?:[.][0-9]+)?)\s*%',text)
        if m:
            result.append(dict(param=m[1],reference=m[2],direction=m[3],op=m[4],pct=m[5],line=line,raw=raw))
        m=re.fullmatch(r'整项接收[：:]\s*必测[：:]?([A-Za-z0-9_()、]+)[，, ]+允许失效数[≤=](\d+)[，, ]+缺测(待判定|失败)',text)
        if m:
            result.append(dict(required=m[1].split('、'),allowed=int(m[2]),missing=m[3],line=line,raw=raw))
    return result


def parse(path, data):
    info = hint(path)
    digest_file = sha(data)
    blocks, errors = [], []
    for sheet, enc, lines in sheets(path, data):
        headers = [i for i, (_, row) in enumerate(lines)
                   if len(row)>1 and row[0].lower().rstrip('.') == 'no' and row[1].upper() == 'P/F']
        if not headers:
            errors.append(sheet+' 未识别 No. 和 P/F')
        last = 0
        for b, h in enumerate(headers):
            head, names = lines[h]
            end = headers[b+1] if b+1 < len(headers) else len(lines)
            start = next((i for i in range(h-1,last-1,-1) if re.match('DeviceID',value(lines[i][1],0),re.I)),last)
            stop = next((i for i in range(h+1,end) if re.match('DeviceID',value(lines[i][1],0),re.I)),end)
            last = stop
            before = lines[start:h]
            def meta(key):
                return next((re.sub('^'+key+r'\s*[:：]?\s*','',' '.join(row).strip(),flags=re.I).strip()
                             for _,row in before if re.match(key,value(row,0),re.I)), '')
            dev, date = meta('DeviceID'), meta('Date')
            try:
                stamp = datetime.strptime(date,'%Y/%m/%d %H:%M:%S').isoformat(' ')
            except ValueError:
                stamp = date
            if stop < h+3:
                errors.append(f'{sheet} 行 {head} 限值区不完整')
                continue
            top, bottom = lines[h+1:h+3]
            cols = []
            for j, name in enumerate(names[2:],2):
                if not name:
                    continue
                x = letter(j+1)
                cond = [[x+str(n), row[j]] for n,row in before if value(row,j) not in ('','-')]
                cols.append(dict(name=name, x=x, j=j, cond=cond, method='静态',
                                 limits=[value(top[1],j),value(bottom[1],j)], loc=[x+str(top[0]),x+str(bottom[0])]))
            if not cols:
                errors.append(f'{sheet} 行 {head} 没有参数')
                continue
            known = bool(dev and date and any(c['name'].lower()=='contest' for c in cols)
                         and any(re.fullmatch('-{5,}',value(r,0)) for _,r in before)
                         and value(top[1],1)=='-' and value(bottom[1],1)=='-')
            chunks = [dict(level='',marker=None,rows=[])]
            notes = []
            for i in range(h+3,stop):
                n,row = lines[i]
                sid, pf = value(row,0),value(row,1)
                if pf.upper() in ('P','F','*F','*P'):
                    chunks[-1]['rows'].append(dict(line=n,raw=sid,id=sid or f'@行{n}',pf=pf,
                                                     cells=[value(row,c['j']) for c in cols]))
                elif not any(row) or re.fullmatch('-{5,}',sid):
                    continue
                elif ('IFSM' in path.upper() and re.fullmatch(r'\d+(\.\d+)?',sid) and not any(row[1:])
                      and any(value(r,1).upper() in ('P','*P','*F','F') for _,r in lines[i+1:stop])):
                    chunks.append(dict(level=sid,marker=n,rows=[]))
                else:
                    notes.append([n,','.join(row)])
            clues = [[n,','.join(r)] for n,r in lines[(0 if b==0 else start):stop]
                     if re.search(r'退化|变化|增幅|降幅|基准|接收|允许失效|degradation|acceptance|Δ',','.join(r),re.I)]
            for k, chunk in enumerate(chunks):
                rows = chunk['rows']
                if not rows:
                    errors.append(f'{sheet} 区块 {b+1} 段 {k+1} 无测量行')
                    continue
                counts=Counter(r['id'] for r in rows)
                mixed=[s for s,v in counts.items() if v>1 and len({r['pf'] for r in rows if r['id']==s})>1]
                canonical = [dev,stamp,[[c['name'],[x[1] for x in c['cond']],c['limits']] for c in cols],
                             chunk['level'],[[r['raw'],r['pf'],r['cells']] for r in rows], [x[1] for x in clues]]
                digest=sha(json.dumps(canonical,ensure_ascii=False).encode())
                warnings=[]
                if not known: warnings.append('限值方向待确认')
                if mixed: warnings.append('重测原判不一致 '+','.join(mixed))
                if notes: warnings.append(f'{len(notes)} 行备注或未解析')
                if info['mixed']: warnings.append('组合项目须拆分编号')
                if not all(r['raw'] for r in rows): warnings.append('无编号，核对顺序与退出后手工映射')
                if info['short'] and re.match(r'\d{4}-', stamp) and stamp[5:10]!=('-'.join(s.zfill(2) for s in info['short'].split('.'))):
                    warnings.append('文件名与 Date 日期不同')
                if 'IFSM' in path.upper():
                    warnings.append('候选挡位，单位待确认' if len(chunks)>1 else '挡位未记录')
                if '100c' in path.lower(): warnings.append('100c 含义待核')
                label=info['label'] if len(chunks)==1 else ('候选初测' if not chunk['level'] else 'IFSM '+chunk['level'])
                blocks.append(dict(**chunk, sheet=sheet, enc=enc, block=b+1, segment=k, head=head,
                    path=path,sha=digest_file,digest=digest,info=info,device=dev,date=stamp,originalDate=date,
                    cols=cols, notes=notes, clues=clues, rules=explicit_rules(clues), direction='上限优先' if known else '待确认',
                    label=label, warnings=warnings, ids=list(counts), retests=len(rows)-len(counts),
                    snippet=lines[max(start,h-7):min(h+6,stop)]))
    return blocks,errors
