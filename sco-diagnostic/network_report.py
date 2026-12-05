"""Summarize local session observations without claiming a network root cause."""
import argparse
import json
from pathlib import Path
from koto_metrics import percentile

MAX_LOG_BYTES = 21 * 1024 * 1024


def analyze_session(path):
    path = Path(path)
    if path.stat().st_size > MAX_LOG_BYTES:
        raise ValueError('Journal trop volumineux (limite : 21 Mio).')
    frames = {'foreground': [], 'background': [], 'unknown': []}
    rtts, steps, waits, budgets = [], [], [], set()
    previous_rtt = None
    sync_samples = wait_samples = unavailable = invalid = 0
    truncated = False
    for line in path.read_text(encoding='utf-8').splitlines():
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError('record')
            event = row.get('event')
            if event == 'logging_limit':
                truncated = True
            if event == 'frame':
                value = row.get('gap_ms')
                if isinstance(value, (int, float)) and 0 <= value < 1e9:
                    visibility = row.get('foreground')
                    scope = 'foreground' if visibility is True else 'background' if visibility is False else 'unknown'
                    frames[scope].append(value)
            elif event == 'rtt':
                value = row.get('ms')
                if isinstance(value, (int, float)) and 0 < value < 1e9:
                    rtts.append(value)
                    if previous_rtt is not None:
                        steps.append(abs(value-previous_rtt))
                    previous_rtt = value
                else:
                    previous_rtt = None
            elif event == 'sync':
                sample = row.get('sample')
                if sample is None:
                    unavailable += 1
                    continue
                if not isinstance(sample, dict) or sample.get('validation') != 'static_only':
                    raise ValueError('sample')
                budget = sample.get('network_budget_frames_candidate')
                wait = sample.get('consecutive_wait_ticks_candidate')
                flag = sample.get('waiting_candidate')
                if type(budget) is not int or not 2 <= budget <= 16 or type(wait) is not int or not 0 <= wait <= 100000 or type(flag) is not bool:
                    raise ValueError('sync values')
                budgets.add(budget)
                waits.append(wait)
                sync_samples += 1
                wait_samples += int(flag)
        except (ValueError, TypeError, KeyError):
            invalid += 1
    def frame_summary(values):
        return {'samples':len(values), 'p95_ms':percentile(values,.95),
                'max_ms':max(values,default=None),
                'gaps_over_33_3_ms':sum(v > 33.3 for v in values)}
    return {
        'schema':1, 'frames':{k:frame_summary(v) for k,v in frames.items()},
        'rtt':{'samples':len(rtts),'median_ms':percentile(rtts,.5),
               'p95_ms':percentile(rtts,.95),'max_ms':max(rtts,default=None),
               'max_adjacent_step_ms':max(steps,default=None)},
        'sync':{'validation':'static_only', 'samples':sync_samples,
                'unavailable_samples':unavailable, 'waiting_samples':wait_samples,
                'max_consecutive_wait_ticks_candidate':max(waits,default=None),
                'network_budget_frames_candidates':sorted(budgets)},
        'input_delay_frames':None, 'packet_loss_percent':None,
        'resend_count':None, 'resend_request_count':None,
        'invalid_records':invalid, 'truncated':truncated,
        'conclusion':'Observations uniquement : cause réseau ou graphique non démontrée.',
        'limits':[
            'Sonde de synchronisation cartographiée statiquement, non validée en combat réel.',
            'Échantillonnage de la sonde à environ 4 Hz : des attentes courtes peuvent être manquées.',
            'Les ticks d’attente ne sont ni des millisecondes, ni un délai bouton-écran.',
            'Les retransmissions ne sont pas encore cartographiées.',
            'Un intervalle entre présentations ne mesure pas directement le temps GPU.',
        ],
    }


def readable_report(report):
    def number(value):
        return '—' if value is None else f'{value:.2f}'
    lines = ['SCO KOTO — Diagnostic online expérimental', '', report['conclusion'], '']
    for key, label in [('foreground','Jeu au premier plan'),('background','Jeu en arrière-plan'),('unknown','Focus inconnu')]:
        item = report['frames'][key]
        lines.append(f"{label} : {item['samples']} intervalles ; p95 {number(item['p95_ms'])} ms ; maximum {number(item['max_ms'])} ms ; {item['gaps_over_33_3_ms']} au-dessus de 33,3 ms.")
    rtt = report['rtt']
    lines += ['', f"RTT : {rtt['samples']} mesures ; médiane {number(rtt['median_ms'])} ms ; p95 {number(rtt['p95_ms'])} ms ; saut maximal entre mesures successives {number(rtt['max_adjacent_step_ms'])} ms."]
    sync = report['sync']
    lines += ['', f"Sync expérimentale : {sync['samples']} lectures acceptées ; {sync['unavailable_samples']} indisponibles.",
              f"Lectures signalant une attente : {sync['waiting_samples']} (ce nombre n’est pas un total de blocages).",
              f"Maximum observé du compteur d’attente : {sync['max_consecutive_wait_ticks_candidate'] if sync['max_consecutive_wait_ticks_candidate'] is not None else '—'} ticks.",
              f"Budgets internes candidats observés : {', '.join(map(str,sync['network_budget_frames_candidates'])) or '—'} frames.",
              'Délai des commandes, pertes et retransmissions : non mesurés.', '', 'Limites :']
    lines.extend('- '+line for line in report['limits'])
    lines += ['', f"Enregistrements invalides ignorés : {report['invalid_records']}",
              'Capture arrêtée à la limite du journal : '+('oui' if report['truncated'] else 'non')]
    return '\n'.join(lines)+'\n'


def export_report(path):
    report = analyze_session(path)
    target = Path(path).with_suffix('.online.txt')
    target.write_text(readable_report(report),encoding='utf-8')
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Analyser un journal local de combat SCO.')
    parser.add_argument('journal',type=Path)
    args = parser.parse_args()
    print(export_report(args.journal))
