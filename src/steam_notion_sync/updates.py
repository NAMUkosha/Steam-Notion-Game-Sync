"""One read-only check and one explicit, field-scoped confirmation."""
from copy import deepcopy
from datetime import date
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from .artwork import preview_artwork, remember_artwork
from .tags import preview_tags
from .notion import plain_text
from .service import game_changes
from .metrics import MetricReader, ALIASES, normalize_values
from .metric_schema import plan_schema, apply_schema
from .query_control import QueryCancelled, checkpoint

CATEGORIES = {'games':'Games & details', 'activity':'Playtime & last played',
              'artwork':'Artwork & icons', 'tags':'Missing tags',
              'prices':'Retail prices', 'achievements':'Achievements'}


def _index(pages):
    result = {}
    for page in pages:
        number = page.get('properties', {}).get('Steam AppID', {}).get('number')
        if number is not None:
            result.setdefault(int(number), []).append(page)
    return result


def _asset(asset):
    asset = asset or {}
    return (asset.get('external') or asset.get('file') or {}).get('url') or asset.get('emoji')


def _artwork_value(page):
    files = page.get('properties', {}).get('封面', {}).get('files') or []
    return _asset(files[0]) if files else None


def prepare_updates(games, pages, categories, *, api_key='', steam_id='', progress=None, schema=None, scan_mode='cached'):
    selected = set(categories)
    if not selected or selected - CATEGORIES.keys():
        raise ValueError('Select at least one supported update type.')
    if schema is None:
        schema = {key:value for page in pages for key,value in page.get('properties', {}).items()}
    metric_schema = plan_schema(schema, selected)
    indexed = _index(pages)
    by_page = {page['id']:page for page in pages}
    groups = {key:{'key':key, 'label':label, 'status':'ready', 'rows':[]} for key,label in CATEGORIES.items() if key in selected}
    operations = {}
    for app_id, records in indexed.items():
        if len(records) > 1:
            for category in selected - {'games','activity'}:
                groups[category]['rows'].append({'name':f'Steam AppID {app_id}', 'app_id':app_id,
                    'kind':'blocked','changes':[], 'message':'Duplicate AppIDs in Notion. Keep one record, then check again.'})

    def operation(key, page, app_id, name):
        if key not in operations:
            operations[key] = {'key':key, 'kind':'update' if page else 'create', 'page_id':page.get('id'),
                               'app_id':app_id, 'name':name, 'body':{'properties':{}},
                               'snapshot':deepcopy(page.get('properties', {})),
                               'before':{'cover':_asset(page.get('cover')), 'icon':_asset(page.get('icon')), 'artwork':_artwork_value(page)}}
        return operations[key]

    virtual = []
    if progress and selected & {'games','activity'}:
        progress('Checking games & details', 0, len(games), '')
    for game in games:
        checkpoint()
        matches = indexed.get(game.app_id, [])
        if len(matches)>1:
            for key in selected & {'games','activity'}:
                groups[key]['rows'].append({'name':game.name,'app_id':game.app_id,'kind':'blocked','changes':[],
                                             'message':'Duplicate AppIDs in Notion. Keep one record, then check again.'})
            continue
        page = matches[0] if matches else {}
        if not page and 'games' not in selected:
            continue
        key = page.get('id') or f'new:{game.app_id}'
        name = plain_text(page.get('properties', {}).get('游戏名称', {}).get('title')) or game.name
        op = None
        if not page:
            op = operation(key, page, game.app_id, game.name)
            op['body']['properties'].update({
                '游戏名称':{'title':[{'text':{'content':game.name}}]}, 'Steam AppID':{'number':game.app_id},
                '游戏平台':{'select':{'name':'Steam'}}, 'Steam 链接':{'url':game.store_url},
                '首次同步':{'date':{'start':date.today().isoformat()}},
            })
            groups['games']['rows'].append({'name':game.name,'app_id':game.app_id,'kind':'create','changes':[],'message':'Create a game record.'})
            virtual.append({'id':key,'properties':{'游戏名称':{'title':[{'plain_text':game.name}]},'Steam AppID':{'number':game.app_id}}})
        differences = game_changes(page, game)
        for category, fields in [('games',{'name','platform','store_url'}),('activity',{'playtime','last_played'})]:
            if category not in selected:
                continue
            changes = [change for change in differences if change['field'] in fields]
            if changes:
                op = op or operation(key,page,game.app_id,name)
                props = op['body']['properties']
                for change in changes:
                    field, value = change['field'], change['after']
                    if field=='name': props['游戏名称']={'title':[{'text':{'content':value}}]}
                    elif field=='platform': props['游戏平台']={'select':{'name':value}}
                    elif field=='store_url': props['Steam 链接']={'url':value}
                    elif field=='playtime': props['游戏时长(h)']={'number':value}
                    elif field=='last_played': props['最近游玩']={'date':{'start':value} if value else None}
                if page or category!='games':
                    groups[category]['rows'].append({'name':name,'app_id':game.app_id,'kind':'update' if page else 'create','changes':changes,'message':''})
    if 'activity' in selected:
        returned = {game.app_id for game in games}
        for app_id, records in indexed.items():
            if app_id not in returned:
                for page in records:
                    groups['activity']['rows'].append({'name':plain_text(page.get('properties',{}).get('游戏名称',{}).get('title')),
                        'app_id':app_id,'kind':'unverified','changes':[],
                        'message':'Not returned by the owned-game API. Shared games may need a Family library import; existing times are kept.'})
    all_pages = pages + virtual
    all_by_page = {page['id']:page for page in all_pages}
    for category, checker in [('artwork',preview_artwork),('tags',preview_tags)]:
        if category not in selected:
            continue
        previous_operations = deepcopy(operations)
        try:
            if progress:
                progress('Checking ' + CATEGORIES[category].lower(), 0, len(all_pages), '')
            eligible = [p for p in all_pages if len(indexed.get(p.get('properties', {}).get('Steam AppID', {}).get('number'), [])) < 2]
            if category=='artwork' and scan_mode in ('quick','full'):
                rows = checker(eligible,games,progress=progress,missing_only=scan_mode=='quick',force=scan_mode=='full')
            else:
                rows = checker(eligible, games, progress=progress) if progress else checker(eligible, games)
            for row in rows:
                public = {'name':row['name'],'app_id':row.get('app_id'),'kind':row['kind'],'message':row.get('message',''),'changes':[]}
                page = all_by_page[row['page_id']]
                public['page_id'] = row['page_id']
                public['app_id'] = row.get('app_id') or page.get('properties', {}).get('Steam AppID', {}).get('number')
                if row['kind'] in ('repair','fill'):
                    app_id = row.get('app_id') or page.get('properties',{}).get('Steam AppID',{}).get('number')
                    op = operations.get(row['page_id']) or operation(row['page_id'],by_page.get(row['page_id'],{}),app_id,row['name'])
                    if category=='tags':
                        op['body']['properties']['游戏标签']={'multi_select':[{'name':tag} for tag in row['tags']]}
                        public['changes']=[{'field':'tags','label':'Tags','before':[],'after':row['tags']}]
                    else:
                        labels = {'cover':'Page cover','artwork':'Artwork property','icon':'Square game icon'}
                        for field in row['fields']:
                            url = row['icon_url'] if field=='icon' else row['url']
                            if field=='artwork':
                                op['body']['properties']['封面']={'files':[{'name':'Steam artwork','type':'external','external':{'url':url}}]}
                            else:
                                op['body'][field]={'type':'external','external':{'url':url}}
                            public['changes'].append({'field':field,'label':labels[field],'before':'Missing or unavailable','after':'Verified Steam image'})
                        if row.get('url'): op['artwork_url']=row['url']
                groups[category]['rows'].append(public)
        except QueryCancelled:
            raise
        except Exception:
            operations = previous_operations
            groups[category]['rows'] = []
            groups[category]['status']='error'
            groups[category]['message']='This category could not be checked. Retry before making changes to it.'
    reader = MetricReader(api_key, steam_id) if selected & {'prices', 'achievements'} else None
    games_by_id = {game.app_id:game for game in games}
    for category in ('prices', 'achievements'):
        if category not in selected:
            continue
        candidates = [p for p in all_pages if p.get('properties', {}).get('Steam AppID', {}).get('number') is not None
                      and len(indexed.get(p['properties']['Steam AppID']['number'], [])) < 2]
        if scan_mode=='quick':
            keys = ('Retail Price',) if category=='prices' else ('Achievements Unlocked','Total Achievements')
            candidates = [p for p in candidates if any(p['properties'].get(metric_schema['names'][key],{}).get('number') is None for key in keys)
                          or (category=='achievements' and int(p['properties']['Steam AppID']['number']) in games_by_id)]
        if progress:
            progress('Checking ' + CATEGORIES[category].lower(),0,len(candidates),'')
        for index, page in enumerate(candidates):
            app_id = int(page['properties']['Steam AppID']['number'])
            name = plain_text(next((v.get('title') for v in page['properties'].values() if 'title' in v), []))
            if progress:
                progress('Checking ' + CATEGORIES[category].lower(), index, len(candidates), name)
            row = {'name':name, 'app_id':app_id, 'kind':'unavailable', 'changes':[], 'message':''}
            if len(indexed.get(app_id, [])) > 1:
                row.update(kind='blocked', message='Duplicate AppIDs in Notion. Keep one record, then check again.')
            else:
                try:
                    owned = games_by_id.get(app_id)
                    activity = [owned.playtime_minutes, owned.last_played_at.isoformat() if owned.last_played_at else None] if owned else None
                    kwargs = {'activity':activity if category=='achievements' else None}
                    if scan_mode=='full':
                        kwargs['force']=True
                    values = reader.get(category, app_id, **kwargs) if category != 'achievements' or (api_key and steam_id) else None
                    values = normalize_values(category, values)
                    if not values:
                        row['message'] = 'Steam data is unavailable or private. Existing values are kept.'
                    else:
                        row['kind'] = 'unchanged'
                        for key, value in values.items():
                            prop = metric_schema['names'][key]
                            before = page['properties'].get(prop, {}).get('number')
                            if before != value:
                                op = operations.get(page['id']) or operation(page['id'], by_page.get(page['id'], {}), app_id, name)
                                op['body']['properties'][prop] = {'number':value}
                                row['kind'] = 'update'
                                row['changes'].append({'field':prop, 'label':prop, 'before':before, 'after':value})
                except QueryCancelled:
                    raise
                except Exception:
                    row['message'] = 'Could not read Steam data after retries. Existing values are kept; check again later.'
            if row['kind'] != 'unchanged':
                groups[category]['rows'].append(row)
        if progress:
            progress('Checking ' + CATEGORIES[category].lower(), len(candidates), len(candidates), '')
    if reader:
        reader.save()
    operations = [op for op in operations.values() if op['body'].get('properties') or op['body'].get('cover') or op['body'].get('icon')]
    new = sum(op['kind']=='create' for op in operations)
    updated = sum(op['kind']=='update' for op in operations)
    attention_ids = {row.get('app_id') or 'page:' + row.get('page_id', row['name']) for group in groups.values() for row in group['rows'] if row['kind'] in ('blocked','unavailable','unverified')}
    changed_ids = {op['app_id'] for op in operations}
    existing_ids = set(indexed)
    return {'operations':operations, 'groups':list(groups.values()), 'schema':metric_schema, 'scan_mode':scan_mode,
            'overview':{'create':new,'update':updated,'unchanged':len(existing_ids - changed_ids - attention_ids),
                        'attention':len(attention_ids), 'incomplete':any(g['status']=='error' for g in groups.values())}}


def public_updates(plan):
    groups = deepcopy(plan['groups'])
    for group in groups:
        group['count'] = sum(row['kind'] in ('create','update','repair','fill') for row in group['rows'])
        group['attention'] = sum(row['kind'] in ('blocked','unavailable','unverified') for row in group['rows'])
    schema_changes = deepcopy(plan.get('schema', {}).get('changes', []))
    return {'overview':plan['overview'], 'groups':groups, 'schema_changes':schema_changes,'scan_mode':plan.get('scan_mode','cached'),
            'has_changes':bool(plan['operations'] or schema_changes)}


def _property_value(value):
    for kind in ('number','url','date','select','multi_select','files','title','rich_text'):
        if kind in value:
            data = value[kind]
            if kind in ('title','rich_text'):
                return ''.join(item.get('plain_text', item.get('text', {}).get('content','')) for item in data or [])
            if kind == 'select':
                return (data or {}).get('name')
            if kind == 'multi_select':
                return sorted(item['name'] for item in data or [])
            if kind == 'files':
                return [_asset(item) for item in data or []]
            return data
    return None


def apply_updates(plan, client, target, progress=None):
    if progress:
        progress(0, len(plan['operations']), None, 'Reading current Notion records')
    pages = client.query_pages(target.data_source_id)
    indexed, by_page = _index(pages), {page['id']:page for page in pages}
    results=[]
    schema_count = apply_schema(plan.get('schema', {}), client, target)
    if schema_count and progress:
        progress(0, len(plan['operations']), {'kind':'schema_updated','count':schema_count}, 'Prepared database properties')
    def perform(op):
        result={'key':op['key'], 'app_id':op['app_id'], 'name':op['name'],'kind':'failed','message':''}
        try:
            matches=indexed.get(op['app_id'],[]) if op['app_id'] else []
            if len(matches)>1:
                raise ValueError('Duplicate AppIDs; check again.')
            if op['page_id']:
                page=by_page.get(op['page_id'])
                if page is None:
                    raise ValueError('Page was removed after checking.')
            elif len(matches)>1:
                raise ValueError('Duplicate AppIDs; check again.')
            else:
                page=matches[0] if matches else None
            body=deepcopy(op['body'])
            props=body.setdefault('properties',{})
            if page:
                current=page.get('properties',{})
                for key in list(props):
                    desired = _property_value(props[key])
                    actual = _property_value(current.get(key, {}))
                    before = _property_value(op.get('snapshot', {}).get(key, {}))
                    if actual == desired or (op['kind'] != 'create' and actual != before):
                        props.pop(key)
                if op['kind']=='create':
                    props.pop('首次同步',None);props.pop('Steam AppID',None)
                if current.get('游戏标签',{}).get('multi_select'):
                    props.pop('游戏标签',None)
                for field in ('cover','icon'):
                    if field in body and _asset(page.get(field))!=op['before'][field]:
                        body.pop(field)
                if '封面' in props and _artwork_value(page)!=op['before']['artwork']:
                    props.pop('封面')
                if not props: body.pop('properties',None)
                if body:
                    client._request('PATCH',f"/pages/{page['id']}",body)
                    result['kind']='updated'
                else: result['kind']='skipped'
            else:
                body['parent']={'type':'data_source_id','data_source_id':target.data_source_id}
                created=client._request('POST','/pages',body)
                indexed[op['app_id']]=[created]
                result['kind']='created'
            if op.get('artwork_url') and (body.get('cover') or body.get('properties',{}).get('封面')):
                try: remember_artwork(op['app_id'],op['artwork_url'])
                except OSError: pass
        except QueryCancelled:
            raise
        except Exception:
            result['message']='Could not apply this item. Retry failed items when your connection is ready.'
        return result

    def task(op):
        fields = op['body'].get('properties', {})
        achievement_keys = set(ALIASES['Total Achievements'] + ALIASES['Achievements Unlocked'])
        label = 'Updating achievements' if achievement_keys & fields.keys() else 'Updating retail prices' if set(ALIASES['Retail Price']) & fields.keys() else 'Updating games'
        return label + ' · ' + op['name']

    def record(op, result):
        results.append(result)
        if progress:
            progress(len(results), len(plan['operations']), result, task(op))

    # Only independent numeric updates overlap. Creates and artwork remain ordered.
    page_ids = [op.get('page_id') for op in plan['operations']]
    def parallel_safe(op):
        body = op['body']
        return (op['kind']=='update' and op.get('page_id') and page_ids.count(op['page_id'])==1
                and not op.get('artwork_url') and set(body)=={'properties'}
                and all(set(value)=={'number'} for value in body['properties'].values()))

    batch = []
    def flush():
        if not batch:
            return
        if len(batch)==1:
            op=batch.pop();record(op,perform(op));return
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures={pool.submit(perform,op):op for op in batch}
            for future in as_completed(futures):
                record(futures[future],future.result())
        batch.clear()

    for op in plan['operations']:
        if parallel_safe(op):
            batch.append(op)
        else:
            flush()
            if progress:
                progress(len(results),len(plan['operations']),None,task(op))
            record(op,perform(op))
    flush()
    return results
