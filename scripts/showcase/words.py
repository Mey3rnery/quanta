"""The sample data of the demo in English, and made-up names where the demo uses real shops (the pictures are public)."""

import inspect
import re

import demo

# real companies with invented prices would look like a claim about them
MADE_UP = {
    "Sigma-Aldrich": "QuimLab", "Synth": "Reagentes do Vale", "Dinâmica": "Cristal Química", "Alfa Aesar": "Norte Química", "Air Liquide": "CrioGás", "White Martins": "GasTec",
    "caminhão White Martins": "caminhão da GasTec", "WM-77310": "GT-77310", "Eckert & Ziegler": "IsoFontes", "Ritverc": "IsoFontes", "CNEN AP-0187/2024": "LIC-0000/2026",
}

demo_entry = re.search(r'entry_body = r"""(.*?)"""', inspect.getsource(demo.seed), re.S)[1]

ENGLISH = {
    "Admin UFX": "Admin", "Física – UFX": "Physics – Northfield", "Carla Mendes": "Clara Bennett", "Marcos Lima": "Mark Lindqvist", "João Souza": "Jonah Reed",
    "Ana Ribeiro": "Anna Riley", "Rafael Costa": "Rafael Cole", "Beatriz Nunes": "Beatrice Nolan",
    "Laboratório de Materiais Magnéticos": "Magnetic Materials Laboratory", "LMM": "MML", "Bloco C, sala 104": "Building C, room 104",
    "Difratômetro de raios X": "X-ray diffractometer", "Difração": "Diffraction", "Sala 104": "Room 104", "Magnetômetro SQUID-VSM": "SQUID-VSM magnetometer", "Magnetometria": "Magnetometry",
    "Transporte": "Transport", "Troca do compressor de hélio": "Replacing the helium compressor", "Forno tubular (uso interno)": "Tube furnace (internal use)",
    "Alvo de Fe₃O₄ 99,9% (2 pol)": "Fe₃O₄ target 99.9% (2 in)", "Transição de Verwey em filmes de Fe₃O₄": "Verwey transition in Fe₃O₄ films",
    "Como a tensão do substrato muda a temperatura de transição dos filmes finos.": "How substrate strain changes the transition temperature of thin films.",
    "Preparação": "Preparation", "Revisão da literatura": "Literature review", "Comprar alvo e substratos": "Buy target and substrates", "Treinamento no SQUID": "SQUID training", "Amostras": "Samples",
    "Crescer os filmes (5 espessuras)": "Grow the films (5 thicknesses)", "Difração de raios X": "X-ray diffraction", "Amostras aprovadas": "Samples approved", "Medidas e análise": "Measurements and analysis",
    "Magnetização × temperatura": "Magnetization × temperature", "Resistência × temperatura": "Resistance × temperature", "Cálculo DFT+U da tensão": "DFT+U strain calculation",
    "Análise conjunta": "Joint analysis", "Escrever o artigo": "Write the paper", "Artigo submetido": "Paper submitted", "Crescimento dos filmes #8 a #12": "Growth of films #8 to #12",
    "Magnetron sputtering a 400 °C. Espessuras: 10, 20, 40, 80 e 160 nm.": "Magnetron sputtering at 400 °C. Thicknesses: 10, 20, 40, 80 and 160 nm.",
    "Óxidos de ferro em filmes finos": "Iron oxides in thin films", "CNPq": "Science Fund", "relatório CNPq": "Science Fund report",
    "Os filmes de 10 e 20 nm ficaram bons.\nFalta confirmar a espessura por refletividade.": "The 10 and 20 nm films came out well.\nThickness still to be confirmed by reflectivity.",
    "Medir a espessura por refletividade": "Measure the thickness by reflectivity", "Mandar a Fig. 1 refeita": "Send the new Fig. 1", "Qualificação: introdução": "Qualifying exam: introduction",
    "## A transição de Verwey\n\nA magnetita muda de condutora para isolante perto de $T_V \\approx 120$ K.": "## The Verwey transition\n\nMagnetite goes from conducting to insulating near $T_V \\approx 120$ K.",
    "Primeira versão da introdução. Está no caminho certo?": "First draft of the introduction. Am I on the right track?", "Sem hélio líquido até sexta-feira": "No liquid helium until Friday",
    "A entrega atrasou. As medidas no **SQUID** abaixo de 77 K ficam para a semana que vem.": "The delivery is late. **SQUID** measurements below 77 K move to next week.",
    "Radioproteção": "Radiation protection", "Segurança química": "Chemical safety", "para medir os filmes de Fe₃O₄": "to measure the Fe₃O₄ films", "Multímetro Keithley 2000": "Keithley 2000 multimeter",
    "Garrafa de LN₂ de 25 L": "25 L LN₂ dewar", "Laboratório de Óptica (UFY)": "Optics Laboratory (Westbrook)", "ramal 4021": "ext. 4021", "Uso do forno tubular": "Using the tube furnace", "POP-07": "SOP-07",
    "Licença de fontes seladas": "Sealed sources licence", "CNEN 00000": "LIC 00000", "capela 2": "fume hood 2",
    "Frasco de acetona aberto perto da placa de aquecimento ligada.": "Open acetone bottle next to a hot plate that was on.",
    "Placa desligada. Sugestão: placa só na capela 1.": "Hot plate turned off. Suggestion: hot plates only in hood 1.", "Óculos de segurança": "Safety glasses", "Universal: óxidos magnéticos": "Magnetic oxides grant",
    "Passagem para o encontro da SBF": "Ticket to the physics meeting", "XRD da amostra LMM-042": "XRD of sample MML-042", "Porta-amostra na bancada.": "Sample holder is on the bench.",
    "Limpeza e alinhamento do goniômetro": "Goniometer cleaning and alignment", "Limpar trilhos": "Clean the rails", "Verificar zero do goniômetro": "Check the goniometer zero", "Medir padrão de Si": "Measure the Si standard",
    "Calibração com padrão NIST LaB6": "Calibration with the LaB6 standard", "Troca do óleo do compressor": "Compressor oil change", "Ruído estranho no shutter": "Odd noise from the shutter",
    "Desde ontem o shutter faz um clique alto ao abrir.": "Since yesterday the shutter clicks loudly when it opens.", "Nível de hélio líquido": "Liquid helium level", "Pressão do tubo": "Tube pressure",
    "Armário de inflamáveis": "Flammables cabinet", "Armário de ácidos": "Acids cabinet", "Geladeira": "Fridge", "Dessecador": "Desiccator", "Gaveta de consumíveis": "Consumables drawer",
    "Acetona P.A.": "Acetone, ACS grade", "Etanol absoluto": "Ethanol, absolute", "Ácido nítrico 65%": "Nitric acid 65%", "Nitrato de ferro(III) nonaidratado": "Iron(III) nitrate nonahydrate",
    "Hexaboreto de lantânio (padrão NIST 660c)": "Lanthanum hexaboride (NIST 660c standard)", "Ácido oleico": "Oleic acid", "limpeza de substratos": "substrate cleaning",
    "síntese sol-gel Fe3O4, lote 12": "Fe3O4 sol-gel synthesis, batch 12", "Luvas nitrílicas M (caixa)": "Nitrile gloves M (box)", "cx": "box", "un": "pc", "Substratos Si(100) 1×1 cm": "Si(100) substrates 1×1 cm",
    "Porta-amostras de quartzo para SQUID": "Quartz sample holders for the SQUID", "Filme Fe3O4 / Si(100) #12": "Fe3O4 / Si(100) film #12",
    "Sol-gel, 3 camadas, recozido 400 °C / 2 h em Ar. XRD agendado.": "Sol-gel, 3 layers, annealed 400 °C / 2 h in Ar. XRD booked.", "Filme #12-a": "Film #12-a", "Filme #12-b": "Film #12-b",
    "Filme #12-a (600 °C)": "Film #12-a (600 °C)", "Corte": "Cut", "serra de diamante, 5×5 mm": "diamond saw, 5×5 mm", "Recozimento": "Annealing", "600 °C por 1 h em Ar": "600 °C for 1 h in Ar",
    "Hidróxido de sódio (lentilhas)": "Sodium hydroxide (pellets)", "limpeza de substratos e síntese": "substrate cleaning and synthesis", "estoque abaixo do mínimo": "stock below the minimum",
    "NF 20931": "INV 20931", "empenho 2026NE000412": "PO 2026-0412", "Óxido de gálio 99,99%": "Gallium oxide 99.99%", "substrato para filmes de Ga2O3 (projeto de óxidos)": "for Ga2O3 films (oxides project)",
    "prazo 45 dias": "delivery in 45 days", "Cofre de fontes (blindado)": "Source safe (shielded)", "Fonte de calibração Am-241 (alfa)": "Am-241 calibration source (alpha)", "Fonte gama Cs-137": "Cs-137 gamma source",
    "Fonte Co-57 para Mössbauer (matriz de Rh)": "Co-57 Mössbauer source (Rh matrix)", "Gadolínio metálico": "Gadolinium metal", "99,9 % (REO)": "99.9 % (REO)", "99,99 %": "99.99 %", "99,95 %": "99.95 %",
    "Óxido de neodímio": "Neodymium oxide", "Alvo de sputtering Ni80Fe20 (permalloy)": "Ni80Fe20 sputtering target (permalloy)", "Ø 2″ × 3 mm, colado em Cu": "Ø 2″ × 3 mm, bonded to Cu",
    "Substrato SrTiO3": "SrTiO3 substrate", "10×10×0,5 mm, uma face polida": "10×10×0.5 mm, one side polished", "grupo de teoria e simulação": "theory and simulation group", "licencas.fis.ufx.br": "licences.example.org",
    "Cluster Dirac": "Dirac cluster", "dirac.fis.ufx.br": "dirac.example.org", "12 nós × 64 núcleos + 2 nós com 4 GPUs. Fila 'long' até 7 dias.": "12 nodes × 64 cores + 2 nodes with 4 GPUs. 'long' queue up to 7 days.",
    "Workstation do grupo (RTX 4090)": "Group workstation (RTX 4090)", "ajuste de curvas M(T) (Python)": "M(T) curve fitting (Python)", "SDumont — projeto magnetismo": "National HPC — magnetism project",
    "Alocação no LNCC até o fim do edital; registre aqui o uso de cada mês.": "Allocation until the end of the call; write down each month's use here.",
    "Dewar de transferência do SQUID. Medir com a vareta toda manhã.": "Transfer dewar for the SQUID. Dip it every morning.", "Nível de He líquido": "Liquid He level", "Nível": "Level", "vareta": "dipstick",
    "Tanque do corredor, abastece os dewars pequenos.": "Tank in the corridor, fills the small dewars.", "Nível (sensor capacitivo)": "Level (capacitive sensor)",
    "Forno tubular (recozimento em atmosfera inerte).": "Tube furnace (annealing in inert atmosphere).", "Pressão no manômetro": "Gauge pressure", "Reserva para redução de óxidos.": "Spare, for reducing oxides.",
    "armadilha fria da evaporadora": "cold trap of the evaporator", "Filmes finos de Fe3O4": "Fe3O4 thin films",
    "Síntese sol-gel, XRD e magnetometria de filmes de magnetita.": "Sol-gel synthesis, XRD and magnetometry of magnetite films.", "Fe3O4 #12: síntese, XRD e M(T)": "Fe3O4 #12: first notes", "SQUID: plano de medidas": "SQUID: measurement plan",
    "Medir $M(T)$ de 5 a 300 K em 1 kOe, com e sem campo no resfriamento (ZFC/FC).": "Measure $M(T)$ from 5 to 300 K at 1 kOe, cooled with and without field (ZFC/FC).",
    "DFT de óxidos": "DFT of oxides", "Fe3O4 e Ga2O3 no Quantum ESPRESSO.": "Fe3O4 and Ga2O3 in Quantum ESPRESSO.", "Convergência de ecutwfc": "ecutwfc convergence", "Testar de 40 a 100 Ry.": "Test from 40 to 100 Ry.",
    "Rascunhos da tese": "Thesis drafts", "Só eu vejo esta página.": "Only I can see this page.", "Kitaev em redes de favo de mel (PRL 2025)": "Kitaev physics in honeycomb lattices", "Kitaev em redes de favo de mel": "Kitaev physics in honeycomb lattices",
    "Revisão: DFT+U e a escolha de U": "Review: DFT+U and how to choose U", "Novo protocolo de calibração do SQUID": "New SQUID calibration protocol",
    "Magnetita em filmes finos: da síntese sol-gel ao XRD": "Magnetite thin films: from sol-gel synthesis to XRD", "Sala 210": "Room 210", "https://meet.example.org/lmm-seminario": "https://meet.example.org/mml-seminar",
    "Spintrônica com materiais 2D": "Spintronics with 2D materials", "Profa. Helena Duarte": "Prof. Helen Durant", "UFY": "Westbrook", "Auditório do Instituto de Física": "Physics auditorium",
    "Reunião do grupo — andamento das amostras": "Group meeting: progress of the samples", "Grupo LMM": "MML group",
    "Bom dia! Reunião de grupo **quinta às 10h**. Tragam os resultados de XRD e de $M(T)$.": "Good morning! Group meeting **Thursday at 10**. Bring your XRD and $M(T)$ results.",
    "Saiu o difratograma da LMM-042 :)": "The diffractogram of MML-042 is here :)", "ajuste_curie_weiss.py": "curie_weiss_fit.py",
    "Ajuste só acima de ~100 K: perto de T_C a lei de Curie-Weiss não vale.": "Fit only above ~100 K: the Curie-Weiss law doesn't hold near T_C.", "Input do cálculo DFT para comparar com a medida:": "DFT input, to compare with the measurement:",
    "ecutwfc = 40 Ry está convergido? Testei 60 e mudou 2 meV/átomo.": "Is ecutwfc = 40 Ry converged? I tried 60 and it changed by 2 meV/atom.",
    "Lembrete: o goniômetro está com manutenção vencida, vou fazer amanhã cedo.": "Reminder: the goniometer is due for maintenance, I'll do it early tomorrow.",
    "Qual dia para o seminário de dezembro?": "Which day for the next seminar?", "Terça 15h": "Tuesday 3 pm", "Quinta 10h": "Thursday 10 am", "Sexta 14h": "Friday 2 pm",
    "Seminário: magnetismo em filmes finos de Fe₃O₄": "Seminar: magnetism in Fe₃O₄ thin films", "Apresentação dos resultados de XRD, SQUID e DFT+U.": "XRD, SQUID and DFT+U results.", "Física & memes": "Physics & memes",
    "Admin UFY": "Admin", "Óptica Quântica – UFY": "Quantum Optics – Westbrook", "Lucas Ferreira": "Luke Ferris", "M(H) a 300 K, amostra UFY-17": "M(H) at 300 K, sample WB-17",
    "QuimLab": "ChemHouse", "Reagentes do Vale": "Valley Reagents", "Cristal Química": "Crystal Chemicals", "Norte Química": "Northern Chemicals", "CrioGás": "CryoGas", "GasTec": "GasTec", "caminhão da GasTec": "GasTec truck",
    "IsoFontes": "IsoSources",
    "Apresento a síntese de filmes de $\\mathrm{Fe_3O_4}$ por sol-gel e a caracterização por XRD.\n\nA largura dos picos dá o tamanho de cristalito pela equação de Scherrer:\n\n$$D = \\frac{K\\lambda}{\\beta\\cos\\theta}$$\n\ne a magnetização segue $M(T) = M_0\\left[1 - (T/T_C)^{3/2}\\right]$ a baixas temperaturas.":
        "Sol-gel synthesis of $\\mathrm{Fe_3O_4}$ films and their XRD characterization.\n\nThe width of the peaks gives the crystallite size (Scherrer):\n\n$$D = \\frac{K\\lambda}{\\beta\\cos\\theta}$$\n\nand the magnetization follows $M(T) = M_0\\left[1 - (T/T_C)^{3/2}\\right]$ at low temperatures.",
    demo_entry: r"""## Synthesis (batch 12)

Precursor: Fe(NO₃)₃·9H₂O (8.08 g, 20 mmol) in ethanol, oleic acid as surfactant. Three layers by
*spin coating* (3000 rpm, 30 s) on Si(100), annealed at 400 °C for 2 h in Ar/H₂ 5 %.

- [x] clean the substrates (acetone → isopropanol → N₂)
- [x] deposit 3 layers
- [ ] measure the thickness
""",
}

PORTUGUESE = re.compile(r"[ãõçáéíóúâêôà]|\b(de|da|do|para|com|em|dos|das|uma|não)\b", re.I)


class Words:
    def __init__(self, english: bool):
        self.there = {k: (ENGLISH.get(v, v) if english else v) for k, v in MADE_UP.items()} | (ENGLISH if english else {})
        self.back = {v: k for k, v in self.there.items() if v not in self.there}  # the demo looks things up by their Portuguese name
        self.english, self.missing = english, set()

    def _walk(self, x, words, note=False):
        if isinstance(x, str):
            if note and x not in words and self.english and PORTUGUESE.search(x):
                self.missing.add(x)
            return words.get(x, x)
        if isinstance(x, dict):
            return {k: self._walk(v, words, note) for k, v in x.items()}
        return [self._walk(v, words, note) for v in x] if isinstance(x, (list, tuple)) else x

    def say(self, x):
        return self._walk(x, self.there, True)

    def unsay(self, x):
        return self._walk(x, self.back) if self.english else x
