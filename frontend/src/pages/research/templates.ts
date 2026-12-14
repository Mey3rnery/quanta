// Ready-made plans. Durations in working days: best / most likely / worst. They are starting points to be changed.
import type { Row } from './model'

type Line = [key: string, title: [pt: string, en: string], est: string, after?: string, phase?: string]
interface Template { id: string; name: [string, string]; lines: Line[] }

const T: Template[] = [
  { id: 'experiment', name: ['Projeto experimental', 'Experimental project'], lines: [
    ['F1', ['Preparação', 'Preparation'], 'phase'],
    ['A', ['Revisão da literatura', 'Literature review'], '8/10/20', '', 'F1'],
    ['B', ['Comprar materiais', 'Buy materials'], '10/30/90', 'A SS+5', 'F1'],
    ['C', ['Treinamento nos equipamentos', 'Training on the instruments'], '3/5/15', '', 'F1'],
    ['F2', ['Amostras', 'Samples'], 'phase'],
    ['D', ['Sintetizar ou crescer as amostras', 'Synthesize or grow the samples'], '10/20/50', 'B, C', 'F2'],
    ['E', ['Caracterizar a estrutura (DRX, MEV)', 'Characterize the structure (XRD, SEM)'], '5/8/15', 'D SS+5', 'F2'],
    ['M1', ['Amostras aprovadas', 'Samples approved'], '0', 'D, E'],
    ['F3', ['Medidas e análise', 'Measurements and analysis'], 'phase'],
    ['G', ['Medidas principais', 'Main measurements'], '10/20/40', 'M1', 'F3'],
    ['H', ['Análise dos dados', 'Data analysis'], '10/15/30', 'G SS+5', 'F3'],
    ['I', ['Repetir o que faltar', 'Repeat what is missing'], '3/7/20', 'H', 'F3'],
    ['J', ['Escrever o artigo', 'Write the paper'], '15/25/60', 'H'],
    ['M2', ['Artigo submetido', 'Paper submitted'], '0', 'I, J'],
  ] },
  { id: 'dft', name: ['Cálculos (DFT)', 'Calculations (DFT)'], lines: [
    ['A', ['Revisão da literatura', 'Literature review'], '5/8/15'],
    ['B', ['Montar a estrutura inicial', 'Build the starting structure'], '1/2/5', 'A SS+3'],
    ['C', ['Escolher funcional e pseudopotenciais', 'Choose functional and pseudopotentials'], '1/3/8', 'A SS+3'],
    ['D', ['Convergência de corte e pontos k', 'Cutoff and k-point convergence'], '2/4/8', 'B, C'],
    ['E', ['Relaxar a estrutura', 'Relax the structure'], '2/5/15', 'D'],
    ['M1', ['Estrutura conferida com o experimento', 'Structure checked against experiment'], '0', 'E'],
    ['G', ['Bandas e densidade de estados', 'Bands and density of states'], '2/4/10', 'M1'],
    ['H', ['Magnetismo e spin-órbita', 'Magnetism and spin-orbit'], '4/10/25', 'M1'],
    ['I', ['Fônons e estabilidade', 'Phonons and stability'], '5/12/40', 'M1'],
    ['J', ['Comparar com a literatura', 'Compare with the literature'], '3/5/10', 'G, H'],
    ['K', ['Escrever', 'Write up'], '10/20/40', 'J, I SS+5'],
    ['M2', ['Artigo submetido', 'Paper submitted'], '0', 'K, I'],
  ] },
  { id: 'masters', name: ['Mestrado (24 meses)', 'Master’s degree (24 months)'], lines: [
    ['F1', ['Formação', 'Coursework'], 'phase'],
    ['A', ['Disciplinas', 'Courses'], '220/240/250', '', 'F1'],
    ['B', ['Revisão da literatura', 'Literature review'], '60/90/130', '', 'F1'],
    ['C', ['Definir o projeto', 'Define the project'], '15/25/50', 'B SS+40', 'F1'],
    ['F2', ['Pesquisa', 'Research'], 'phase'],
    ['D', ['Aprender as técnicas', 'Learn the techniques'], '30/45/80', 'C', 'F2'],
    ['E', ['Primeiros resultados', 'First results'], '50/80/130', 'D', 'F2'],
    ['G', ['Resultados principais', 'Main results'], '80/120/170', 'E', 'F2'],
    ['F3', ['Escrita e defesa', 'Writing and defense'], 'phase'],
    ['H', ['Texto da qualificação', 'Qualifying exam text'], '20/30/50', 'E SS+40', 'F3'],
    ['M1', ['Qualificação', 'Qualifying exam'], '0', 'H, A', 'F3'],
    ['I', ['Escrever a dissertação', 'Write the dissertation'], '50/70/110', 'G SS+60, M1', 'F3'],
    ['J', ['Revisão do orientador', 'Advisor’s review'], '10/15/30', 'I, G', 'F3'],
    ['K', ['Formar a banca e enviar o texto', 'Form the committee and send the text'], '20/25/35', 'J', 'F3'],
    ['M2', ['Defesa', 'Defense'], '0', 'K', 'F3'],
    ['L', ['Correções e entrega final', 'Corrections and final copy'], '10/20/40', 'M2', 'F3'],
  ] },
  { id: 'undergrad', name: ['Iniciação científica (12 meses)', 'Undergraduate research (12 months)'], lines: [
    ['A', ['Estudo dirigido', 'Guided reading'], '20/30/45'],
    ['B', ['Treinamento no laboratório', 'Laboratory training'], '5/10/20', 'A SS+10'],
    ['C', ['Primeiras medidas ou cálculos', 'First measurements or calculations'], '30/45/70', 'A, B'],
    ['D', ['Relatório parcial', 'Interim report'], '5/8/15', 'C'],
    ['M1', ['Relatório parcial entregue', 'Interim report delivered'], '0', 'D'],
    ['E', ['Medidas ou cálculos finais', 'Final measurements or calculations'], '40/60/90', 'C'],
    ['G', ['Relatório final', 'Final report'], '8/12/20', 'E, M1'],
    ['H', ['Apresentação (jornada de IC)', 'Presentation'], '3/5/10', 'G SS+5'],
    ['M2', ['Relatório final entregue', 'Final report delivered'], '0', 'G, H'],
  ] },
  { id: 'paper', name: ['Escrever um artigo', 'Write a paper'], lines: [
    ['A', ['Definir a mensagem e as figuras', 'Decide the message and the figures'], '1/3/7'],
    ['B', ['Fazer as figuras', 'Make the figures'], '3/7/15', 'A'],
    ['C', ['Métodos e resultados', 'Methods and results'], '4/7/15', 'A'],
    ['D', ['Introdução e discussão', 'Introduction and discussion'], '4/8/20', 'B, C'],
    ['E', ['Revisão dos coautores', 'Co-authors’ review'], '5/10/30', 'D'],
    ['G', ['Ajustar ao formato da revista', 'Fit the journal’s format'], '1/2/5', 'E'],
    ['M1', ['Submetido', 'Submitted'], '0', 'G'],
    ['H', ['Pareceres', 'Referee reports'], '20/45/120', 'M1'],
    ['I', ['Responder aos revisores', 'Reply to the referees'], '5/12/30', 'H'],
    ['M2', ['Aceito', 'Accepted'], '0', 'I'],
  ] },
]

export const templates = (pt: boolean) => T.map((x) => ({ id: x.id, name: x.name[pt ? 0 : 1], steps: x.lines.filter((l) => l[2] !== 'phase').length }))

export function templateRows(id: string, pt: boolean): Row[] {
  return T.find((x) => x.id === id)!.lines.map(([key, title, est, after = '', phase = '']) => {
    const base = { key, title: title[pt ? 0 : 1], phase }
    if (est === 'phase') return { ...base, kind: 'phase' as const }
    if (est === '0') return { ...base, kind: 'milestone' as const, after: after.split(', ').filter(Boolean) }
    const [best, days, worst] = est.split('/').map(Number)
    return { ...base, best, days, worst, after: after.split(', ').filter(Boolean) }
  })
}
