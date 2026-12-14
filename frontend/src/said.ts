// Names of columns and units come from the readers on the server, in Portuguese, and are kept with the data. This is how they are shown in English.
import i18n from './i18n'

const EN: Record<string, string> = {
  Canal: 'Channel', 'Canal único': 'Single channel', 'Coeficiente de extinção': 'Extinction coefficient', Comprimento: 'Length', 'Comprimento de onda': 'Wavelength', Contagens: 'Counts', contagens: 'counts', 'contagens/s': 'counts/s', Corrente: 'Current',
  'Deslocamento químico': 'Chemical shift', Diodo: 'Diode', Emissão: 'Emission', Energia: 'Energy', 'Energia cinética': 'Kinetic energy', 'Energia de ligação': 'Binding energy', 'Energia do fóton': 'Photon energy', 'Energia total': 'Total energy', 'Feixe único': 'Single beam',
  Fluxo: 'Flow', 'Força total': 'Total force', Fotoacústico: 'Photoacoustic', Frequência: 'Frequency', Integrada: 'Integrated', Intensidade: 'Intensity', 'Intensidade relativa': 'Relative intensity', Interferograma: 'Interferogram', Magnetização: 'Magnetization',
  'Magnetização absoluta': 'Absolute magnetization', 'Magnetização total': 'Total magnetization', 'Mapa de intensidade total': 'Total intensity map', Média: 'Mean', 'Média planar': 'Planar average', 'Número de onda': 'Wavenumber', 'Parte imaginária': 'Imaginary part', 'Parte real': 'Real part',
  Passo: 'Step', 'Perda de energia': 'Energy loss', Ponto: 'Point', Porcentagem: 'Percentage', 'Potencial médio planar': 'Planar average potential', Pressão: 'Pressure', Temperatura: 'Temperature', Tempo: 'Time', Tensão: 'Voltage', Transmissão: 'Transmission', Velocidade: 'Velocity',
  direto: 'direct', indireto: 'indirect', cadastro: 'registered',
}

/** The first word of "indireto (Γ → X)" is translated too. */
export function said(text: string): string {
  if (i18n.language !== 'en') return text
  return EN[text] ?? text.replace(/^(direto|indireto)(?= \()/, (m) => EN[m])
}
