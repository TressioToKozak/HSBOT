"""Read-only AI panel with explicit knowledge and inference blockers."""
import textwrap
from pathlib import Path
import cv2
from PIL import Image, ImageDraw, ImageFont
from .knowledge import reconstruct, known

LABELS = {'confirmed':'potwierdzona','uncertain':'niepewna','unknown':'nieznana'}
BLOCKERS = {
 'screen_client_version_unknown':'Nie odczytano wersji prawdziwego klienta.',
 'screen_simulator_version_mismatch':'Wersja gry rozni sie od wersji symulatora.',
 'missing_features':'Niepelne cechy obserwacji.',
 'missing_card_indices':'Niepelne identyfikatory lub warianty kart.',
 'missing_verified_legal_mask':'Brak zweryfikowanej maski 245 akcji.',
 'unverified_observation_origin':'Pochodzenie obserwacji nie zostalo w pelni potwierdzone.',
 'no_legal_actions':'Brak legalnej akcji w tej chwili.'
 ,'tracker_unresolved_conflicts':'Sprzeczne obserwacje w pamieci; wymagane wyjasnienie lub nowa sesja.'
}


def display(reading):
    value=reading.get('value')
    if value is None: value='?'
    elif isinstance(value,bool): value='tak' if value else 'nie'
    elif isinstance(value,list): value='/'.join(map(str,value))
    return str(value)+' ['+LABELS.get(reading.get('status'),'nieznana')+']'


def ranking_html(report):
    """Standalone full ranking, usable from file:// without fetch/CORS."""
    from html import escape
    selection=report.get('move_report',{}).get('selection',{})
    selected=selection.get('selected') or {}
    live=report.get('execution_diagnostic',{}).get('live_mode') or 'live_execution' in report
    mode='LIVE INPUT' if live else 'DRY_RUN'
    def safe(value):return escape(str(value))
    rows=[]
    log_section=''
    bridge=report.get('log_bridge')
    if bridge:
        log_rows=''.join('<tr>'+''.join('<td>'+safe(row.get(k,''))+'</td>' for k in
            ('rank','action','logit','accepted','reason'))+'</tr>' for row in bridge.get('ranking',[]))
        log_section=('<h2>Log + aktualny ekran — bez wejścia</h2><p>'+safe(bridge.get('status'))+': '+safe(bridge.get('reason'))+
            '</p><p>Propozycja: '+safe(bridge.get('selected'))+'</p><p>Oczekująca akcja: '+safe(bridge.get('pending_action'))+
            '</p><p>Zaobserwowane zgodne skutki (nie przypisane botowi): '+safe(len(bridge.get('effects',[])))+
            '</p><table><tr><th>Ranking</th><th>Akcja</th><th>Logit</th><th>Kandydat</th><th>Powód</th></tr>'+log_rows+'</table>')
    for row in selection.get('ranking',[]):
        css='selected' if row['action']==selected.get('action') else ''
        cells=[row['rank'],row['action'],row['name'],f"{row['logit']:.4f}",row['legality'],row['outcome'],
               row['reason'],', '.join(row.get('missing',[]))]
        rows.append('<tr class="'+css+'">'+''.join('<td>'+safe(c)+'</td>' for c in cells)+'</tr>')
    return ('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="3">'
        '<title>Ranking BC+GRU '+mode+'</title><style>body{background:#111;color:#eee;font:15px sans-serif}'
        'table{border-collapse:collapse}td,th{border:1px solid #555;padding:6px}th{position:sticky;top:0;background:#222}'
        '.selected{background:#16432b}img{max-width:100%}</style><h2>Ranking BC+GRU '+mode+'</h2>'
        +log_section+'<p>Klatka: '+safe(report.get('timestamp','?'))+'</p><h3>Wybór z samego obrazu: '+safe(selected.get('name','brak'))+'</h3>'
        '<p>'+safe(selection.get('reason',''))+'</p><p>Najpierw potwierdzone aktywne ruchy, potem zachowania UI. '
        'Oceny modelu nie są pewnością rozpoznania. WaitUntilCombat/ObserveCombat są osobnymi '
        'zachowaniami bez wejścia; EndTurn w tabeli oznacza natywną akcję symulatora.</p><table><thead><tr>'+
        ''.join('<th>'+h+'</th>' for h in ['Ranking','Akcja','Nazwa','Logit','Legalność','Ocena selektora','Powód','Braki'])+
        '</tr></thead><tbody>'+''.join(rows)+'</tbody></table><img src="latest_panel.png">')


def diagnostic_lines(report):
    state=report.get('reconstruction') or reconstruct(report['state'])
    lines=['STAN GRY', 'Bohater: '+display(state.get('hero',{}).get('name',{})),
           'Faza: '+display(state['phase']), 'Wersja klienta: '+display(state.get('client_version',{}))]
    if report.get('log_bridge'):
        bridge=report['log_bridge'];selected=bridge.get('selected')
        lines+=['LOG + EKRAN: '+bridge['status'],bridge.get('reason') or '',
                'Propozycja bez wykonania: '+str(selected['action'] if selected else '?'),
                'Oczekiwanie na skutek: '+str(bridge.get('pending_action'))]
    scene=report.get('scene_analysis',{})
    if scene.get('value')=='game_over' and scene.get('status')=='observed':
        lines+=['MECZ ZAKONCZONY', 'Miejsce: '+str(scene.get('placement','?')),
                'Wynik odczytany z ekranu; nie jest wynikiem autonomicznej gry programu.']
    proposal_insert_position=len(lines)
    for i,power in enumerate(state.get('hero',{}).get('powers',[])):
        lines.append(f'Moc {i}: '+display(power.get('identity',{})))
    if report.get('replay'):
        replay=report['replay']
        lines.append(f'Odtwarzanie: {replay["position"]}/{replay["total"]}'+(' - koniec' if replay.get('ended') else ''))
    for key,label in [('gold','Zloto'),('health','Zdrowie'),('armor','Pancerz'),('tavern','Karczma'),
                      ('refresh_price','Koszt odswiezenia'),('upgrade_price','Koszt ulepszenia')]:
        lines.append(label+': '+display(state['fields'].get(key,{})))
    for area,label in [('shop','SKLEP'),('board','PLANSZA'),('hand','REKA')]:
        zone=state['zones'][area]
        lines += ['',label+' | pelne pokrycie: '+display(zone.get('complete',{}))]
        cards=zone.get('cards',[])
        if zone.get('slot_states'):
            labels=[]
            for item in zone['slot_states']:
                reading=item['occupied']
                labels.append(str(item['index'])+':'+('zajety' if reading.get('value') is True else 'pusty' if reading.get('value') is False else '?'))
            lines.append('Sloty logiczne: '+', '.join(labels))
            lines.append('Puste sloty nie maja wymyslonych wspolrzednych karty.')
        if not cards:
            if known(zone.get('complete',{})) and zone['complete']['value'] is True and known(zone.get('count',{})) and zone['count']['value']==0:
                lines.append('Potwierdzona pusta strefa (0 kart).')
            else: lines.append('Brak detekcji; zawartosc pozostaje nieznana.')
            if zone.get('last_seen_cards'):
                remembered=[c.get('name',{}).get('value') or c.get('identity',{}).get('value') or '?' for c in zone['last_seen_cards']]
                lines.append('Ostatnio widziane (nie stan obecny): '+', '.join(remembered))
        for card in cards:
            order=card.get('visual_order',{}).get('value','?')
            name=card.get('name',{}).get('value') or card.get('family',{}).get('value') or '?'
            lines.append(f'{order}. {name} [{LABELS.get(card.get("name",{}).get("status"),"nieznana")}]')
            lines.append('  slot '+display(card.get('slot',{}))+'; zloty '+display(card.get('golden',{})))
            lines.append('  ATK '+display(card.get('attack',{}))+'; HP '+display(card.get('health',{})))
    for opponent in state.get('opponents',[]):
        names=[c.get('name',{}).get('value') or c.get('identity',{}).get('value') or '?' for c in opponent['last_seen_board'].get('cards',[])]
        lines += ['', 'PAMIEC PRZECIWNIKA '+str(opponent['relative_index'].get('value')),
                  'Ostatnia widziana plansza: '+(', '.join(names) or '?'),
                  'Dowod pamieci: '+display(opponent.get('memory_verified',{})),
                  'Zarejestrowano: '+opponent.get('observed_at','?')]
    adapter=report.get('adapter',{})
    memory=report.get('tracker',{})
    if memory:
        lines += ['', 'PAMIEC ROZGRYWKI',f'Klatki: {memory.get("frames",0)}; sesja: {memory.get("session_id","?")}',
                  f'Odzyskane fakty: {memory.get("recovered_confirmed_facts",0)}',
                  f'Dodatkowe cechy: {memory.get("additional_known_features",0)}; indeksy: {memory.get("additional_known_cards",0)}',
                  f'Pamietani przeciwnicy: {memory.get("remembered_opponents",0)}; sprzecznosci: {len(memory.get("conflicts",[]))}',
                  'Ostatnie zmiany:']
        for change in memory.get('recent_changes',[])[-8:]:
            lines.append(change['timestamp']+' '+change['kind']+' ['+LABELS.get(change['status'],'?')+']')
        if memory.get('last_observed_combat_result'):
            lines.append('Ostatni ZAOBSERWOWANY wynik: '+display(memory['last_observed_combat_result']))
        lines.append('Niewidoczne wartosci dynamiczne sa niepewne.')
    actions=report.get('visible_actions',{})
    comparison=report.get('legal_comparison',{})
    lines += ['', 'LEGALNOSC',f'Pewne legalne: {len(actions.get("confirmed_legal",[]))}; nieznane: {actions.get("unknown_count","?")}',
              'Porownanie z TavernGym: '+comparison.get('status','unavailable')]
    if actions.get('confirmed_legal'):
        import taverngym
        lines.append('Potwierdzone akcje: '+', '.join(taverngym.action_name(i) for i in actions['confirmed_legal']))
    if comparison.get('mismatches'): lines.append('NIEZGODNOSCI: '+str(comparison['mismatches']))
    for action in actions.get('possible_actions',[]): lines.append('Kandydat UI: '+action['name']+' [niepewna, nie ruch PPO]')
    partial=report.get('partial_policy')
    if partial:
        lines += ['', 'NOWY AGENT: PARTIAL BC',f'Historia: {partial.get("history_length",0)} / 3 obserwacje',
                  f'Tokeny nierozpoznanych kart: {partial.get("unknown_card_tokens",0)}',
                  'Analiza sieci: '+('wykonana' if partial.get('analysis_performed') else 'zablokowana'),
                  'Nie wymaga kompletu 3227 cech i 124 indeksow.',
                  'Braki legalnosci: '+', '.join(partial.get('missing_legal_information',[])),
                  f'Stary adapter (tylko porownanie): {adapter.get("known_features",0)}/3227']
    else:
        lines += ['', 'WEJSCIE PPO',f'Cechy: {adapter.get("known_features",0)}/{adapter.get("total_features",3227)}',
              f'Karty: {adapter.get("known_cards",0)}/{adapter.get("total_cards",124)}',
              'Maska legalnosci: '+('znana' if adapter.get('legal_mask_known') else 'nieznana'),
                  'Brakujace grupy: '+', '.join(f'{k}: {v}' for k,v in adapter.get('missing_groups',{}).items())]
    for group in (adapter.get('missing_groups',{}) if not partial else {}):
        example=next((n for n in adapter.get('missing_feature_names',[]) if n.split('[')[0].split('.')[0]==group),None)
        if example: lines.append('  np. '+example)
    move=report.get('move_report')
    if move:
        proposal_start=len(lines)
        raw=move.get('raw_proposal') or {}
        legal=move.get('raw_legality') or {}
        subset=move.get('verified_ui_subset_proposal') or {}
        lines += ['', 'PROPOZYCJA BC: NIEZWERYFIKOWANA',
                  str(raw.get('action','?'))+' '+str(raw.get('name','brak')),
                  'Legalnosc propozycji: '+str(legal.get('status','unknown')),
                  'Powod: '+str(legal.get('reason',move.get('analysis_error',''))),
                  'AI WSROD POTWIERDZONYCH ZACHOWAN UI:',
                  str(subset.get('action','?'))+' '+str(subset.get('name','brak')),
                  'Liczba dostepnych kandydatow: '+str(subset.get('candidate_count',0)),
                  'To nadal diagnostyka, bez wykonania.']
        if subset.get('name')=='WaitUntilCombat':lines.append('EndTurn -> oczekiwanie na walke; bez przycisku i bez klikniecia.')
        selection=move.get('selection',{})
        selected=selection.get('selected') or {}
        lines += ['', 'WYBOR Z PELNEGO RANKINGU BC: '+str(selection.get('status','brak')),
                  str(selected.get('action','?'))+' '+str(selected.get('name','brak')),
                  'Powod wyboru/blokady: '+str(selection.get('reason','')),
                  'Aktywne potwierdzone: '+str(selection.get('active_candidates',0)),
                  'RANKING (pelne 245 w JSON):']
        rows=selection.get('ranking',[])
        displayed=rows[:10]
        if selected and not any(r['action']==selected['action'] for r in displayed):
            displayed+= [r for r in rows if r['action']==selected['action']]
        for row in displayed:
            lines.append(f"#{row['rank']} {row['name']} {row['logit']:.3f} [{row['legality']}, {row['outcome']}]: {row['reason']}")
        for path in legal.get('missing',[]):lines.append('Brak do oceny propozycji: '+path)
        for reason in move.get('execution_blockers',[]):lines.append('WYKONANIE ZABLOKOWANE: '+reason)
        proposal_lines=lines[proposal_start:]
        del lines[proposal_start:]
        lines[proposal_insert_position:proposal_insert_position]=proposal_lines+['']
    hand_analysis=report.get('hand_card_analysis')
    for preflight in report.get('card_action_preflight',[]):
        lines.append('BUY/PLAY '+str(preflight['action'])+' ['+preflight['status']+'] braki: '+', '.join(preflight['missing']))
    for floating in report.get('floating_cards',[]):
        lines.append('KARTA POZA SLOTAMI: '+str(floating.get('name'))+'; indeks reki nieznany; bbox='+str(floating['bbox']))
    for link in report.get('card_motion',{}).get('links',[]):
        lines.append('HISTORIA RODZINY [niepewne]: '+link['family_id']+' '+str((link.get('before') or {}).get('area','wiele mozliwych zrodel'))+' -> '+
                     str(link['after']['area'])+'; nie potwierdza wykonania ruchu')
    for preview in report.get('card_previews',[]):
        lines.append('PODGLAD KARTY: '+str(preview.get('name'))+' bbox='+str(preview['bbox'])+
                     ' [niepewne]; strefa i slot nieznane; nie potwierdza legalnosci')
    client=report.get('client_actions')
    lifecycle=report.get('session_guard')
    if lifecycle:
        lines[proposal_insert_position:proposal_insert_position]=['','CYKL DIAGNOSTYCZNY: '+lifecycle['status'],
            'Nowa propozycja: '+str(lifecycle.get('new_advisory',False)),
            'Wykonanie przez program: '+str(lifecycle.get('executed',False)),
            str(lifecycle.get('reason','')),'']
    if client:
        details=['','KONTRAKTY KLIENTA: RUCHY I BLOKADY',
                 'Potwierdzone typy: '+', '.join(client.get('confirmed_types',[]))]
        for row in client.get('actions',[]):
            details.append(f"{row['action']} {row['name']} [{row['status']}] koszt={row.get('price')}: {row['reason']}")
        for option in (client.get('hero_selection') or {}).get('options',[]):
            details.append('Bohater fizyczny slot '+str(option['physical_slot'])+': '+str(option['name'].get('value'))+
                           '; dostepnosc '+str(option['available'].get('value'))+' ['+option['available']['status']+']')
        if client.get('hero_selection'):
            details.append('Akceptacja bohatera: '+client['hero_selection']['accept_enabled']['status'])
        if client.get('hero_choice_verification'):
            details.append('Zaobserwowany wybor bohatera: '+str(client['hero_choice_verification']))
        for option in (client.get('client_selection') or {}).get('options',[]):
            details.append('Opcja karty '+str(option['slot'])+' bbox='+str(option['bbox'])+
                           ' ['+option['available']['status']+']; tozsamosc nieznana')
        lines[proposal_insert_position:proposal_insert_position]=details+['']
    requested=report.get('requested_play_validation')
    if hand_analysis or requested:
        details=['','KARTA REKI 0 / DODATKOWY AUDYT PLAY(0,6)']
        if hand_analysis:
            details += ['Reka 0: '+str(hand_analysis.get('name','?'))+' ['+hand_analysis.get('status','unknown')+']',
                        'Typ: '+str(hand_analysis.get('kind','?')),
                        'Koszt w bazie (nie dowod ceny zagrania): '+str(hand_analysis.get('catalog_cost','?')),
                        'ID rodziny: '+str(hand_analysis.get('family_id','?'))]
        if requested:
            details += ['Wynik: '+requested['status']]
            details += ['Powod: '+r for r in requested['reasons']]
            details += ['Cel wykonania: '+str(requested.get('target'))]
        lines[proposal_insert_position:proposal_insert_position]=details+['']
    result=report['recommendation']
    heading=('BRAMKA WYKONANIA: '+('GOTOWA' if result['status']=='ready' else 'ZABLOKOWANA')) if move else ('RUCH AI: '+('DOSTEPNY' if result['status']=='ready' else 'ZABLOKOWANY'))
    lines += ['',heading]
    if result.get('name'): lines.append(result['name'])
    blockers=adapter.get('blockers',[]) if not partial else []
    for blocker in blockers: lines.append('- '+BLOCKERS.get(blocker,blocker))
    if not blockers and result.get('reason'): lines.append(result['reason'])
    execution=report.get('execution_diagnostic')
    if execution:
        calibration=execution['calibration']
        result = report.get('live_execution') or {}
        mode = 'LIVE INPUT' if execution.get('live_mode') or result else 'DIAGNOSTYKA BEZ KLIKNIEC'
        if result:
            lines.insert(0, 'LIVE INPUT '+str(result.get('status'))+' '+str(result.get('reason')))
        if report.get('hero_option_plan'):
            option = report['hero_option_plan']
            lines.append('Portret UI '+str(option.get('action'))+' '+str(option['status'])+' '+str(option.get('reason','')))
        lines += ['', 'WYKONAWCA: '+mode,
                  'Rozmiar: '+str(calibration['frame_size'])+'; skala: '+str(calibration['profile_scale']),
                  'Polozenie okna: '+str(calibration['screen_logical_origin']),
                  'Bramka wykonawcy: '+execution['status']]
        for row in execution['slots']:
            lines.append(f"{row['area']} slot={row['slot'].get('value','?')} order={row['visual_order'].get('value','?')}: {row.get('center',{})} [{row['status']}]")
        lines.append('Przewidywany cel: '+str(execution['anticipated_target'].get('target')))
        lines.append('Cel wybranego ruchu diagnostycznego: '+str(execution.get('selected_advisory_target',{}).get('target')))
        for item in execution.get('legal_ui_targets',[]):
            lines.append('Legalny cel UI '+str(item['action'])+': '+str(item.get('target'))+' ['+item['status']+']')
        for reason in execution['reasons']: lines.append('BLOKADA: '+reason)
    lines += ['', 'Pewnosc jest statusem dowodu, nie procentem.',
              'Pelna lista brakujacych pol jest w report.json.',
              'Nie uzupelniamy stanu symulacja.']
    return lines


def diagnostic_image(frame,report):
    preview=Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
    overlay=ImageDraw.Draw(preview)
    regions=report.get('regions',{'shop':[417,264,1059,242],'board':[411,498,1059,249]})
    refw,refh=report.get('reference_size',[1920,1080])
    if abs(frame.shape[1]/frame.shape[0]-refw/refh)<.03:
        for area in ('shop','board','hand'):
            if area not in regions: continue
            ox,oy,rw,rh=regions[area]
            for index,card in enumerate(report['state'].get(area,{}).get('candidates',[]),1):
                x,y,w,h=card['bbox'];ch={'shop':242,'board':249,'hand':150}[area]
                x,w=x*rw/1059,w*rw/1059;y,h=y*rh/ch,h*rh/ch
                sx,sy=frame.shape[1]/refw,frame.shape[0]/refh
                overlay.rectangle(((ox+x)*sx,(oy+y)*sy,(ox+x+w)*sx,(oy+y+h)*sy),outline='#fbbf24',width=3)
                text=card.get('artwork_identity',{}).get('name') or f'{area} ?{index}'
                overlay.text(((ox+x)*sx,(oy+y)*sy),text+' ?',fill='#fbbf24')
    preview.thumbnail((1120,630))
    wrapped=[part for line in diagnostic_lines(report) for part in (textwrap.wrap(line,width=48) or [''])]
    canvas=Image.new('RGB',(1570,max(760,55+len(wrapped)*22)),'#101827')
    canvas.paste(preview,(10,40));draw=ImageDraw.Draw(canvas)
    path=Path('C:/Windows/Fonts/segoeui.ttf')
    font=ImageFont.truetype(str(path),16) if path.exists() else ImageFont.load_default()
    draw.text((15,8),'Hearthstone Observer - diagnostyka AI / tylko obserwacja',fill='white',font=font)
    draw.text((15,685),report.get('timestamp',''),fill='#e2e8f0',font=font)
    source=report.get('source','?')
    draw.text((15,710),'Zrodlo: '+(Path(source).name if source!='live_window' else source),fill='#e2e8f0',font=font)
    for i,line in enumerate(wrapped): draw.text((1140,40+i*22),line,fill='#e2e8f0',font=font)
    return canvas


def run_panel(process,live=False,interval=2,close_after_ms=None):
    import queue
    import threading
    import tkinter as tk
    from tkinter.scrolledtext import ScrolledText
    from PIL import ImageTk
    root=tk.Tk();root.title('Hearthstone Observer - AI i brakujace dane');root.geometry('1450x850')
    root.columnconfigure(0,weight=2);root.columnconfigure(1,weight=1);root.rowconfigure(1,weight=1)
    status=tk.StringVar(value='Odczyt... Dla live okno Hearthstone musi byc aktywne.')
    tk.Label(root,textvariable=status,anchor='w').grid(row=0,column=0,columnspan=2,sticky='ew')
    label=tk.Label(root,bg='#101827');label.grid(row=1,column=0,sticky='nsew')
    details=ScrolledText(root,width=55,bg='#101827',fg='#e2e8f0',font=('Segoe UI',11),wrap='word')
    details.grid(row=1,column=1,sticky='nsew');details.configure(state='disabled')
    events=queue.Queue();stop=threading.Event()
    def worker():
        while not stop.is_set():
            try:
                frame,report=process()
                image=diagnostic_image(frame,report).crop((0,0,1135,675))
                events.put(('image',(image,report)))
            except Exception as exc: events.put(('error',str(exc)))
            if not live: return
            stop.wait(max(.5,interval))
    def set_details(text):
        details.configure(state='normal');details.delete('1.0','end');details.insert('end',text);details.configure(state='disabled')
    def poll():
        try:
            while True:
                kind,value=events.get_nowait()
                if kind=='image':
                    image,report=value
                    image.thumbnail((max(100,label.winfo_width()),max(100,label.winfo_height())))
                    label.picture=ImageTk.PhotoImage(image);label.configure(image=label.picture,text='')
                    set_details('\n'.join(diagnostic_lines(report)))
                    status.set('Klatka: '+report.get('timestamp','?'))
                else:
                    label.configure(image='',text='Brak aktualnej klatki - rekomendacja niedostepna',fg='white')
                    label.picture=None;set_details('PPO ZABLOKOWANE\n'+value);status.set(value)
        except queue.Empty: pass
        if not stop.is_set(): root.after(200,poll)
    root.protocol('WM_DELETE_WINDOW',lambda:(stop.set(),root.destroy()))
    if close_after_ms is not None: root.after(close_after_ms,lambda:(stop.set(),root.destroy()))
    threading.Thread(target=worker,daemon=True).start();root.after(200,poll);root.mainloop()
