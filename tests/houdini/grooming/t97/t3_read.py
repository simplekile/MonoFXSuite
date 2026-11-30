import json,sys
for p in sys.argv[1:]:
    d=json.load(open(p+'/accept.json',encoding='utf-8'))
    def walk(o,path,out):
        if isinstance(o,dict):
            if 'display_s' in o and ('off_deg' in o): out.append((path.split('/')[-1],o['display_s'],o['off_deg']))
            for k,v in o.items(): walk(v,path+'/'+str(k),out)
        elif isinstance(o,list):
            for i,v in enumerate(o): walk(v,path+'/'+str(i),out)
        return out
    def e2(o):
        out=[]
        def w(o,path):
            if isinstance(o,dict):
                if path.split('/')[-1].startswith('e2'): out.append(json.dumps(o)[:200])
                for k,v in o.items(): w(v,path+'/'+str(k))
            elif isinstance(o,list):
                for v in o: w(v,path)
        w(o,''); return out
    print(p, d.get('started'), walk(d,'',[]))
