/**
 * LaTeX helpers shared by the notebook and the chat.
 */

/** Macros from the `physics` package (and a few common ones) that KaTeX lacks. */
export const KATEX_MACROS: Record<string, string> = {
  '\\ket': '\\left|#1\\right\\rangle',
  '\\bra': '\\left\\langle#1\\right|',
  '\\braket': '\\left\\langle#1\\right\\rangle',
  '\\ketbra': '\\left|#1\\right\\rangle\\!\\left\\langle#2\\right|',
  '\\expval': '\\left\\langle#1\\right\\rangle',
  '\\mel': '\\left\\langle#1\\middle|#2\\middle|#3\\right\\rangle',
  '\\abs': '\\left|#1\\right|',
  '\\norm': '\\left\\lVert#1\\right\\rVert',
  '\\qty': '\\left(#1\\right)',
  '\\dd': '\\mathrm{d}',
  '\\dv': '\\frac{\\mathrm{d}#1}{\\mathrm{d}#2}',
  '\\pdv': '\\frac{\\partial #1}{\\partial #2}',
  '\\vb': '\\mathbf{#1}',
  '\\vu': '\\hat{\\mathbf{#1}}',
  '\\grad': '\\nabla',
  '\\curl': '\\nabla\\times',
  '\\divergence': '\\nabla\\cdot',
  '\\laplacian': '\\nabla^2',
  '\\tr': '\\operatorname{tr}',
  '\\Tr': '\\operatorname{Tr}',
  '\\order': '\\mathcal{O}\\left(#1\\right)',
  '\\comm': '\\left[#1,#2\\right]',
  '\\acomm': '\\left\\{#1,#2\\right\\}',
  '\\R': '\\mathbb{R}',
  '\\C': '\\mathbb{C}',
  '\\N': '\\mathbb{N}',
  '\\Z': '\\mathbb{Z}',
  '\\Q': '\\mathbb{Q}',
  '\\unit': '\\,\\mathrm{#1}',
}

// Common commands people type with "/" instead of "\" (the #1 LaTeX typo in chats).
const COMMANDS = [
  'int', 'iint', 'iiint', 'oint', 'sum', 'prod', 'lim', 'frac', 'dfrac', 'sqrt', 'partial', 'nabla', 'infty',
  'alpha', 'beta', 'gamma', 'Gamma', 'delta', 'Delta', 'epsilon', 'varepsilon', 'zeta', 'eta', 'theta', 'Theta',
  'kappa', 'lambda', 'Lambda', 'mu', 'nu', 'xi', 'Xi', 'pi', 'Pi', 'rho', 'sigma', 'Sigma', 'tau', 'phi', 'Phi',
  'varphi', 'chi', 'psi', 'Psi', 'omega', 'Omega', 'hbar', 'cdot', 'times', 'pm', 'mp', 'leq', 'geq', 'neq',
  'approx', 'equiv', 'propto', 'sim', 'to', 'rightarrow', 'leftarrow', 'Rightarrow', 'langle', 'rangle',
  'left', 'right', 'mathrm', 'mathbf', 'mathcal', 'vec', 'hat', 'bar', 'dot', 'ddot', 'tilde', 'sin', 'cos',
  'tan', 'exp', 'ln', 'log', 'det', 'ket', 'bra', 'braket', 'dagger', 'otimes', 'oplus', 'quad', 'text',
  'begin', 'end', 'cdots', 'ldots', 'dv', 'pdv', 'abs', 'norm',
]
const SLASH = new RegExp(`/(${COMMANDS.join('|')})(?![A-Za-z])`, 'g')
const MATH = /\$\$[\s\S]+?\$\$|\$[^$\n]+?\$|\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\]/g

/** "/int" inside math → "\int". Returns null when nothing looks wrong. */
export function fixSlashCommands(text: string): { fixed: string; found: string[] } | null {
  const found = new Set<string>()
  const fixed = text.replace(MATH, (seg) =>
    seg.replace(SLASH, (_m, cmd: string) => {
      found.add(cmd)
      return `\\${cmd}`
    }),
  )
  return found.size ? { fixed, found: [...found] } : null
}

export function hasMath(text: string): boolean {
  MATH.lastIndex = 0
  return MATH.test(text)
}

/** Ready-made snippets for the Σ menu. `|` marks where the cursor goes. */
export const SNIPPETS: { label: string; tex: string }[] = [
  { label: 'Fração', tex: '$\\frac{|}{}$' },
  { label: 'Integral', tex: '$\\int_{a}^{b} | \\, dx$' },
  { label: 'Somatório', tex: '$\\sum_{n=0}^{\\infty} |$' },
  { label: 'Raiz', tex: '$\\sqrt{|}$' },
  { label: 'Derivada', tex: '$\\dv{|}{x}$' },
  { label: 'Derivada parcial', tex: '$\\pdv{|}{t}$' },
  { label: 'Ket / bra-ket', tex: '$\\braket{\\phi|\\psi}$|' },
  { label: 'Vetor', tex: '$\\vb{|}$' },
  { label: 'Matriz 2×2', tex: '$$\\begin{pmatrix} | & \\\\ & \\end{pmatrix}$$' },
  { label: 'Equação em destaque', tex: '$$|$$' },
  { label: 'Unidade', tex: '$| \\unit{meV}$' },
  { label: 'Incerteza', tex: '$| \\pm $' },
]

/** Insert a snippet in a textarea at the cursor; returns [newText, cursorPos]. */
export function insertSnippet(text: string, start: number, end: number, tex: string): [string, number] {
  const caret = tex.indexOf('|')
  const clean = tex.replace('|', '')
  const before = text.slice(0, start)
  const pad = before && !/\s$/.test(before) ? ' ' : ''
  const next = before + pad + clean + text.slice(end)
  return [next, before.length + pad.length + (caret >= 0 ? caret : clean.length)]
}
