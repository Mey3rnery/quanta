// Built-in entry templates. They are plain block lists, so any of them can be changed and saved as the
// lab's own template. Texts come from the locale files (notebook.tpl.*).
import type { TFunction } from 'i18next'

type B = Record<string, unknown>
const h = (text: string, level = 2): B => ({ type: 'heading', props: { level }, content: text })
const p = (text = ''): B => ({ type: 'paragraph', content: text })
const ul = (text = ''): B => ({ type: 'bulletListItem', content: text })
const ol = (text = ''): B => ({ type: 'numberedListItem', content: text })
const todo = (text = ''): B => ({ type: 'checkListItem', props: { checked: false }, content: text })
const math = (latex: string): B => ({ type: 'math', props: { latex } })
const table = (rows: string[][]): B => ({ type: 'table', content: { type: 'tableContent', rows: rows.map((cells) => ({ cells })) } })
const note = (text: string): B => ({ type: 'quote', content: text })

export interface Template { id: string; icon: string; name: string; description: string; tags: string[]; blocks: B[]; mine?: boolean; shared?: boolean; author?: string | null }

export function builtinTemplates(t: TFunction): Template[] {
  const k = (s: string) => t(`notebook.tpl.${s}`)
  return [
    {
      id: 'measure', icon: 'measure', name: k('measure'), description: k('measureDesc'), tags: [k('tagMeasure')],
      blocks: [
        h(k('goal')), p(),
        h(k('sample')), table([[k('sampleCol'), k('origin'), k('dims'), k('obs')], ['', '', '', '']]),
        h(k('setup')), table([[k('param'), k('value'), k('unit')], [k('temperature'), '', 'K'], [k('field'), '', 'T'], [k('equipment'), '', '']]),
        h(k('procedure')), ol(), ol(),
        h(k('results')), note(k('chartTip')), p(),
        h(k('conclusions')), p(),
        h(k('next')), todo(),
      ],
    },
    {
      id: 'simulation', icon: 'simulation', name: k('simulation'), description: k('simulationDesc'), tags: [k('tagSimulation')],
      blocks: [
        h(k('goal')), p(),
        h(k('system')), p(k('systemHint')),
        h(k('parameters')), table([[k('param'), k('value')], [k('code'), ''], [k('functional'), ''], [k('pseudo'), ''], ['ecutwfc / ENCUT', ''], [k('kmesh'), ''], [k('smearing'), '']]),
        h(k('resources')), table([[k('cluster'), k('nodes'), k('walltime'), k('jobId')], ['', '', '', '']]),
        h(k('results')), note(k('chartTip')), p(),
        h(k('files')), ul(),
        h(k('next')), todo(),
      ],
    },
    {
      id: 'synthesis', icon: 'synthesis', name: k('synthesis'), description: k('synthesisDesc'), tags: [k('tagSynthesis')],
      blocks: [
        h(k('goal')), p(),
        h(k('safety')), todo(k('ppe')), todo(k('fds')), todo(k('hood')),
        h(k('reagents')), table([[k('reagent'), k('lot'), k('amount'), 'mmol', k('eq')], ['', '', '', '', '']]),
        h(k('conditions')), table([[k('temperature'), k('time'), k('atmosphere'), k('solvent')], ['', '', '', '']]),
        h(k('procedure')), ol(), ol(),
        h(k('yield')), math('\\eta = \\frac{m}{m_{\\max}} \\times 100\\%'), p(),
        h(k('characterization')), ul(),
        h(k('observations')), p(),
      ],
    },
    {
      id: 'meeting', icon: 'meeting', name: k('meeting'), description: k('meetingDesc'), tags: [k('tagMeeting')],
      blocks: [
        h(k('participants')), ul(),
        h(k('agenda')), ol(), ol(),
        h(k('discussion')), p(),
        h(k('decisions')), ul(),
        h(k('tasks')), todo(k('taskHint')),
      ],
    },
    {
      id: 'sop', icon: 'sop', name: k('sop'), description: k('sopDesc'), tags: [k('tagSop')],
      blocks: [
        h(k('goal')), p(),
        h(k('scope')), p(),
        h(k('safety')), todo(k('ppe')), todo(k('risks')),
        h(k('materials')), ul(),
        h(k('steps')), ol(), ol(), ol(),
        h(k('waste')), p(),
        h(k('references')), ul(),
      ],
    },
  ]
}
