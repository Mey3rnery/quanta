# Roadmap do Quanta

Quanta é um **caderno de laboratório eletrônico (ELN) + sistema de gestão de laboratório (LIMS)**
para grupos de física experimental e computacional. Este documento guarda a visão completa;
os itens marcados já existem.

Legenda: ✅ pronto · 🔜 próximo · ⬜ planejado

---

## 0. Fundação ✅

- ✅ Usuários, login (Argon2 + sessão em cookie httpOnly), papéis: admin, técnico/gestor, membro, convidado
- ✅ Log de auditoria (quem fez o quê e quando)
- ✅ SQLite (uso local) ou PostgreSQL (servidor/nuvem), migrações com Alembic
- ✅ Interface React + Mantine, português e inglês, tema claro/escuro
- ✅ Docker + docker-compose (servidor do lab ou nuvem)
- ✅ Notificações no app (sino) e por e-mail (SMTP), no idioma de cada pessoa
- ✅ Laboratórios com chefe, técnicos e membros; vários labs no mesmo servidor
- ⬜ Grupos/equipes e permissões por projeto
- ⬜ Login institucional (LDAP / OAuth / ORCID)
- ✅ Limite de tentativas de login (5 por usuário / 30 por endereço em 15 min); verificação em duas etapas (TOTP)
  com códigos de recuperação; o admin desliga para quem perdeu o celular
- ✅ Backup automático diário (banco + anexos + chave, com hashes), página do admin para fazer/baixar/apagar;
  restauração conferida por `quanta restore` (servidor parado)
- ✅ App instalável no celular e no computador (PWA: manifesto, ícones, service worker; instruções no Perfil)

## 1. Caderno ✅ (base) → expandir

- ✅ Projetos (experimental / computacional / misto), entradas Markdown + LaTeX
- ✅ Revisões imutáveis com cadeia SHA-256 e verificação
- ✅ Anexos endereçados por conteúdo, tags, busca full-text
- ✅ Editor de blocos estilo Notion (BlockNote): tabelas, listas de tarefas, imagens, fórmulas LaTeX e gráficos de
  dados dentro da entrada; modelos prontos (medida, simulação, síntese, reunião, POP) e modelos do laboratório
- ✅ Assinatura de entradas (senha + código 2FA) e testemunha (co-assinatura, com aviso e recusa com motivo)
- ✅ Carimbo de tempo confiável RFC 3161 nas assinaturas (`QUANTA_TSA_URL`; testado com DigiCert e Sectigo), .tsr
  conferível com `openssl ts -verify`
- ⬜ Assinatura com certificado digital ICP-Brasil / PAdES no PDF exportado
- ✅ Citar com `@` no editor: amostras e itens do inventário, equipamentos, dados, reservas e outras entradas;
  cada página mostra "Citado no caderno" e os dados ligados
- ✅ Comentários nas entradas (fora da cadeia assinada) e menções `@pessoa` que avisam, no texto e nos comentários
- ⬜ Busca full-text nativa no PostgreSQL (tsvector)

## 2. Equipamentos ✅ (base) → expandir

- ✅ Cadastro: fabricante, modelo, nº de série, patrimônio, localização, técnico responsável
- ✅ Situação: disponível, em manutenção, fora de serviço (com observação)
- ✅ **Agendamento** em calendário semanal: pedidos de qualquer laboratório, sem sobreposição,
  regras (duração máxima, antecedência), técnico aprova e chefe é avisado, treinamento exigido
- ✅ **Tempo de máquina**: check-in/check-out, horas por pessoa
- ✅ Link iCal pessoal (Google Agenda, Outlook, celular)
- ⬜ Manuais e fotos; fila de espera; reservas recorrentes; relatórios de uso por projeto/período (CSV/PDF)
- ✅ **Manutenção preventiva**: planos por tempo e/ou horas de uso, checklists, lembretes
- ✅ **Manutenção corretiva**: chamados abertos por qualquer pessoa, situação, comentários,
  fora de serviço (avisa quem tem reserva), tempo parado e custo no histórico
- ✅ **Manutenção preditiva**: sensores com chave própria, limites de atenção/alarme, gráfico,
  chamado automático no alarme e previsão de quando o limite será atingido (tendência)
- ✅ Calibrações: certificado, empresa, validade
- ⬜ Relatórios de custo e disponibilidade por equipamento/período; anexos (fotos, notas fiscais)
- ⬜ Coleta de sensores por MQTT/Modbus/OPC-UA; detecção de anomalias além da tendência linear
- ✅ Etiqueta com QR code no equipamento → abre a página dele no celular
- ✅ Integração com o caderno: na reserva, "Registrar no caderno" (entrada já citando reserva e equipamento) e
  "Enviar dados desta medida" (dados ligados à reserva e ao equipamento)

## 2b. Rede entre laboratórios e integrações ✅ (federação) → expandir

- ✅ **Federação**: servidores Quanta de laboratórios diferentes se conectam por um código de
  convite; cada um vê e reserva equipamentos do outro, e a aprovação acontece no servidor dono
  do equipamento. Pedidos assinados (HMAC), fila com reenvio quando o parceiro está fora do ar
- ⬜ Federação: compartilhar agenda de seminários, caderno/projetos colaborativos, inventário
  entre parceiros; diretório de parceiros de parceiros
- ✅ **E-mail integrado** (IMAP/SMTP): ler, buscar, responder, encaminhar, anexos, pastas,
  imagens externas bloqueadas, enviar para o chat; senhas criptografadas
- 🔜 OAuth para Microsoft 365/Outlook e Gmail (sem senha de app); responder ao chat pelo e-mail
- ✅ Eventos do chat com "Adicionar à agenda" (Google, Outlook, .ics) e no link iCal pessoal
- ✅ **Google Agenda / Outlook / CalDAV** com sincronização nos dois sentidos, Minha agenda,
  aviso de conflito ao reservar
- ⬜ **Google Drive / OneDrive / Nextcloud**: anexar arquivos direto da nuvem e salvar exportações
- ⬜ Avisos em Slack, Microsoft Teams, Telegram ou WhatsApp
- ⬜ API pública com tokens para scripts e instrumentos

## 2c. Mensagens ✅ (base) → expandir

- ✅ Conversas diretas e grupos, tempo real, Markdown + LaTeX, imagens, arquivos, código com
  comentários por linha, respostas, edição, silenciar, cópia por e-mail opcional
- ✅ **Anotador de PDF**: marca-texto, retângulo, caneta, comentários com respostas, tempo real,
  exportação com anotações PDF padrão
- ⬜ A mesma camada de desenho para imagens; marca-texto que segue o texto selecionado
- ⬜ Responder pelo e-mail (depende da etapa de e-mail integrado)
- ⬜ Conversas com pessoas de laboratórios parceiros (via federação)
- ⬜ Busca nas mensagens; menções (@pessoa); reações; mensagens fixadas
- ⬜ Compartilhar entradas do caderno, reservas e chamados direto na conversa

## 3. Inventário ✅ (primeira versão)

- ✅ Reagentes com CAS (dígito verificador conferido), fórmula, massa molar, fornecedor, lote,
  pureza, validade, data de abertura, pictogramas GHS e frases H, FDS/certificados anexados
- ✅ Busca no **PubChem** pelo CAS ou nome (preenche nome, fórmula e massa molar)
- ✅ Consumíveis, peças e amostras (com a origem: de qual reagente/amostra vieram)
- ✅ Locais em árvore (sala › armário › prateleira) por laboratório
- ✅ Movimentações (entrada, uso, ajuste, descarte) com histórico de quem e para quê
- ✅ Estoque mínimo e validade: alerta uma vez para técnico e responsável (sino + e-mail)
- ✅ Etiqueta com QR para imprimir; leitura pela câmera (ou o app de câmera do celular abre o link)
- ✅ CSV do inventário e relatório de produtos controlados (Polícia Federal / Exército) por período
- ✅ Pedidos de compra com cotações (PDF do orçamento), aprovação pelo técnico, compra e recebimento direto no estoque
- ✅ Compatibilidade de armazenamento: aviso de produtos incompatíveis no mesmo armário (ácido × base, oxidante ×
  inflamável, ácido × cianeto, reage com água)
- ✅ Custos: gasto por mês, fornecedor e projeto; consumo do estoque pelo preço pago; planilha de pedidos
- ✅ Física: fontes radioativas (isótopo, atividade de hoje pelo decaimento, licença CNEN, teste de
  fuga, relatório), materiais (terras raras, alvos de sputtering, monocristais, substratos) e
  licenças de software (VASP, Mathematica… com assentos e validade)
- ✅ Importar a planilha que o laboratório já usa (.xlsx/.csv, com prévia); GHS automático do PubChem
- ✅ Amostras e reagentes citados no caderno aparecem na página do item, com os dados medidos nelas
- ⬜ Baixa automática de estoque ao citar um reagente com quantidade

## 4. Gases e criogenia ✅ (primeira versão)

- ✅ Cilindros, dewars, tanques, linhas e geradores: gás, pureza, fornecedor, nº de série, capacidade,
  local, equipamento ligado, pictogramas, alugado/devolver até, teste hidrostático/inspeção
- ✅ **Medidores manuais e automáticos no mesmo gráfico**: o técnico define grandeza, unidade, eixo
  (nome, mínimo, máximo, log) e limites; qualquer membro registra a leitura (ou cola várias de uma
  planilha/caderno); um sensor pode enviar sozinho pela chave; dá para ter as duas coisas
- ✅ Rotina de leitura manual (ex.: nível de He todo dia) com lembrete quando atrasa
- ✅ Previsão de quando o nível chega ao alarme (funciona com poucas leituras à mão)
- ✅ Trocas, reabastecimentos, entregas e devoluções com histórico e custo
- ✅ Pedidos de N₂/He líquido: aluno pede, técnico entrega (e desconta do tanque)
- ⬜ Recuperação de hélio (volume recuperado × consumido), pedidos ao fornecedor por e-mail
- ⬜ Mapa de cilindros por sala, checklist de segurança (correntes, reguladores, O₂ ambiente)

## 5. Computação ✅ (primeira versão)

- ✅ Clusters, servidores, workstations, GPUs, nuvem e alocações externas (SDumont, CENAPAD…)
- ✅ Horas de CPU/GPU por pessoa e por conta/projeto; histórico de 12 meses; CSV para relatórios
- ✅ Importação automática do Slurm (`sacct` via cron, sem o Quanta acessar o cluster) ou JSON
  para outros escalonadores; reenvio não duplica; login do cluster vinculado à pessoa
- ✅ Uso anotado à mão (servidor sem escalonador, centro externo)
- ✅ Cotas mensais com aviso em 80 % (pessoa) e 100 % (pessoa + chefia)
- ✅ Licenças de software no inventário (VASP, Mathematica… com assentos e validade)
- ⬜ Monitoramento de nós (carga, disco, temperatura) usando os medidores
- ⬜ Registro de simulações no caderno: parâmetros, commit do código, ambiente, seed, hardware

## 6. Agenda do laboratório ✅ (primeira versão)

- ✅ Seminários, journal clubs, reuniões de grupo, colóquios, defesas, qualificações, minicursos
- ✅ Apresentador do laboratório ou convidado (nome + instituição); resumo com Markdown e LaTeX;
  slides e artigos anexados; local e link online
- ✅ Aviso a todos ao agendar, mudar ou cancelar; lembrete um dia antes
- ✅ Presença (vou / não vou); seminários abertos a todos do servidor (colóquios, defesas)
- ✅ Rodízio de apresentadores (quem apresentou há mais tempo vem primeiro)
- ✅ Entram sozinhos na Minha agenda, no link iCal e nas agendas sincronizadas (Google, Outlook, CalDAV)
- ⬜ Compartilhar com laboratórios parceiros (federação); gravação e ata da reunião no caderno

## 7. Dados e medidas ✅ (primeira versão) → expandir

- ✅ Envio de vários arquivos (arrastar e soltar), reconhecimento automático do formato, colunas com
  unidades e metadados; formatos ainda não lidos ficam guardados para baixar
- ✅ Leitores (Python puro): CSV/TSV/colunas (unidades em "T (K)", vírgula decimal, cabeçalho
  comentado), Excel .xlsx, .xy/.xye, PANalytical .xrdml, Rigaku .ras, Quantum Design MPMS/PPMS .dat
  (escolhe M×T ou M×H sozinho), JCAMP-DX (AFFN e compressão DIF/DUP), saída do pw.x (QE), OSZICAR (VASP)
- ✅ Gráfico com várias curvas, log, zoom arrastando, cursor com valores; comparar arquivos
  (normalizar, deslocar)
- ✅ Ajuste linear com incertezas e R²; Curie-Weiss (θ, C) e Arrhenius (Eₐ); picos com FWHM,
  distância interplanar e tamanho de cristalito (Scherrer)
- ✅ Exportar as colunas lidas em CSV; baixar o original; compartilhar com o laboratório
- ⬜ **Plotares** (programa de gráficos de um colega): os gráficos do Quanta ficam no básico, para ver se o dado está
  bom; para editar, exportar, eixos personalizados e análise séria, botão "Abrir no Plotares" (falta saber o formato)
- ✅ Estrutura de bandas e DOS: saída do `pw.x` (bands/nscf, com spin), `dos.x`/`projwfc.x`, `vasprun.xml`
  e `DOSCAR` do VASP; rótulos Γ, X, L… achados sozinhos pela estrutura do próprio arquivo; gap direto/indireto;
  zero em E_F ou no topo da valência (ajustável e salvo)
- ✅ Leitores de instrumentos (Python puro, testados com arquivos reais de projetos abertos): Bruker DIFFRAC .raw
  (v3) e .uxd; XPS em VAMAS (Kratos, Thermo, CasaXPS) e SPECS .xy, uma região por dado, em energia de ligação;
  Galactic/Thermo .spc (IR, Raman, NIR, UV-Vis, massa); Renishaw .wdf (Raman, média de mapas); Bruker OPUS (FTIR);
  FITS (tabelas e espectros 1D). Eixo x invertido sozinho para energia de ligação e número de onda; Scherrer
  usa o comprimento de onda do arquivo
- ✅ Imagens: TIFF (ImageJ, FEI/Thermo, Zeiss, DM; LZW/Deflate/PackBits; pilhas), Gatan DM3/DM4, FITS 2D, com
  visualizador (mapas de cor, contraste automático, barra de escala, valor sob o cursor, perfil de linha, quadros)
- ✅ Leitores por bibliotecas especializadas (RosettaSciIO, astropy, fabio, gwyfile, galvani, brukeropus, h5py,
  Pillow): Velox .emd, TIA .ser, Bruker .bcf/.spx, JEOL, EDAX, MRC, mapas Raman com imagem de intensidade e foto,
  Horiba, Nanonis, Gwyddion, detectores de raios X (CBF/EDF), BioLogic .mpr, NeXus/HDF5, fotos em cores
- ⬜ FFT e medidas na imagem; clicar no mapa para ver o espectro do ponto
- ⬜ Próximos leitores: Bruker .brml e .raw v1/v2/v4, OMNIC .spa
- ✅ Ligar dados a amostra, equipamento, reserva e entrada do caderno pela interface; gráficos dentro do caderno

### Formatos planejados (referência)

Leitores como plugins: detectam o formato, extraem dados + metadados para um modelo comum
(eixos, unidades, metadados) e geram gráfico automático. Bibliotecas abertas como
RosettaSciIO, xylib, h5py, astropy, galvani, brukeropus, ASE e pymatgen cobrem boa parte.

| Área | Formatos |
|---|---|
| Genéricos | CSV/TSV/TXT, Excel, JSON, HDF5, NetCDF, NeXus (.nxs), .npy/.npz, .mat, LabVIEW .tdms, Igor .ibw/.pxp, Origin .opj |
| Difração de raios X | .xy/.xye, .xrdml (Malvern Panalytical), .raw/.brml (Bruker), .rasx/.ras (Rigaku), .uxd, .cif |
| XPS / espectroscopias | VAMAS .vms, SpecsLab .sle/.xml, Thermo .avg |
| Raman / FTIR / UV-Vis | .spc (Galactic), .wdf (Renishaw), .spa/.spg (OMNIC), OPUS (.0, .1…), JCAMP-DX (.jdx/.dx), .sp (PerkinElmer) |
| Microscopia | .dm3/.dm4 (Gatan), .emd, .ser/.emi (FEI), .tif com metadados, .sxm/.dat (Nanonis), .spm (Bruker), .gwy |
| Astro / partículas | FITS, ROOT |
| Eletroquímica / transporte | .mpr/.mpt (BioLogic), Keithley/Lakeshore logs, PPMS/MPMS (.dat) |
| Magnetometria / ressonância | Quantum Design .dat, Bruker EPR (.dsc/.dta) |
| Simulação | QE (.in/.out/.xml), VASP (POSCAR, OUTCAR, vasprun.xml), CUBE, XYZ, LAMMPS dump, CASTEP, Gaussian .log |


## 8. Exportação ✅ (primeira versão)

- ✅ Entrada do caderno em PDF (compilado com LaTeX no servidor quando houver xelatex/pdflatex),
  LaTeX (.tex), Markdown com metadados, e pacote .zip (tex, md, anexos e registro de integridade)
- ✅ Sem LaTeX no servidor: "Imprimir / salvar como PDF" no navegador, com as fórmulas renderizadas
- ✅ Projeto inteiro em PDF/LaTeX (sumário, uma seção por entrada) e no formato aberto `.eln`
  (RO-Crate 1.1) para levar a eLabFTW, Kadi4Mat, RSpace e outros
- ✅ Segurança: fórmulas com comandos que leem/escrevem arquivos são recusadas; compilação sem
  shell, sem Lua e sem caminhos absolutos
- ✅ Já existiam: CSV de inventário, computação e dados; iCal; etiquetas QR
- ⬜ Relatório de equipamento (uso, manutenção) em PDF; importar `.eln` de outros cadernos

## 9. Ferramentas científicas ✅

- ✅ Assistente de input DFT: lê CIF (expande as operações de simetria), POSCAR/CONTCAR (escala,
  volume, cartesiano/direto) e XYZ (molécula em caixa); gera `pw.x` do Quantum ESPRESSO (scf, relax,
  vc-relax, nscf, bandas; PBE/PBEsol/LDA; smearing; spin; DFT+U no cartão `HUBBARD` do QE ≥ 7.1;
  SOC; D3) e POSCAR/INCAR/KPOINTS do VASP (+U, MAGMOM, dica de POTCAR); malha k pela densidade
- ✅ Validado rodando o `pw.x` 7.2 com inputs gerados (Si a partir de CIF; Fe bcc magnético com +U)
- ✅ Rede de Bravais e caminho de bandas (Setyawan-Curtarolo, as 14 redes e 25 variantes) em Python puro:
  célula primitiva pelos átomos, redução de Delaunay, grupo pontual do cristal; validado contra o pymatgen
  em 70 estruturas. Gera `K_POINTS crystal_b` (QE) e `KPOINTS` em modo de linha (VASP), opção de célula
  primitiva padrão, `nbnd`, nscf com tetraedros + entrada do `dos.x`
- ✅ Validado rodando o `pw.x` 7.2: Si scf → bandas (gap indireto 0,57 eV, PBE) → nscf → `dos.x`
- ✅ **PDOS** do `projwfc.x`: arrastar todos os `.pdos_*` juntos (ou um .zip) vira um conjunto só, com total,
  soma por elemento e por elemento + orbital (s, p, d, f), spin ↑/↓; E_F tirado da saída do pw.x enviada junto
- ✅ **Bandas e DOS/PDOS lado a lado**, no mesmo eixo e com o mesmo zero de energia
- ✅ **Comparar estruturas de bandas** (com/sem SOC, PBE × HSE, +U…): cada cálculo com sua cor e seu zero de
  energia, caminhos alinhados pelos rótulos, gap de cada um na legenda
- ✅ Arquivos como saem dos programas: janela de energia automática, E_F de metais tirado da saída do scf enviada
  junto, rótulos de picos sem cortar
- ✅ **Equação de estado** (Birch-Murnaghan 3ª ordem): saídas do pw.x/OUTCAR ou tabela V × E → V₀, parâmetro
  de rede na célula convencional, B₀ e B₀'; avisos de intervalo ruim; idêntico ao `ev.x` do QE no Si
- ✅ **Massa efetiva** de elétrons e buracos (leves e pesados) em cada direção que sai do topo da valência e do
  fundo da condução; validada no Si (malha fina L–Γ–X); avisa quando a malha é grossa e quantos pontos usar
- ✅ **Convergência** (aba própria): várias saídas scf/OUTCAR → séries de corte e de malha k separadas sozinhas,
  ΔE por átomo e ΔP, valor recomendado; a malha k do QE é deduzida dos pontos irredutíveis
- ✅ **Relaxação** (relax/vc-relax): energia, força, pressão e volume a cada passo; estrutura final em
  POSCAR/CIF/XYZ ou direto no assistente DFT ("Usar no próximo cálculo")
- ✅ **Fat bands**: saída de bandas do pw.x + saída do `projwfc.x` (ou vasprun.xml + PROCAR) no mesmo envio;
  peso de cada elemento/orbital como bolinhas sobre as bandas; projeções de outro cálculo são recusadas
- ✅ **Fônons**: dispersão do `matdyn.x` (rótulos Γ, X… pela saída do scf/ph.x enviada junto) e `band.yaml` do
  phonopy; DOS de fônons ao lado; cm⁻¹/THz/meV; alerta de frequências imaginárias
- ✅ **Momentos magnéticos** por átomo (pw.x e OUTCAR, este também por orbital) e magnetização total/absoluta a
  cada iteração do scf; ordem FM/AFM/ferri
- ✅ **Propriedades ópticas** (`epsilon.x`, VASP LOPTICS): ε₁, ε₂, n, κ, absorção, refletividade, EELS
- ✅ **Visualizador 3D** da célula (3Dmol.js) e da zona de Brillouin com o caminho k (Three.js)
- ✅ **Densidade de carga e potencial** (.cube do pp.x, CHGCAR/PARCHG/ELFCAR/LOCPOT): isosuperfície 3D (±) com
  os átomos e média planar ao longo de c
- ⬜ Corte 2D da densidade, diferença de densidades, função trabalho a partir do LOCPOT
- ✅ **Superfície de Fermi** a partir do `.bxsf` (fs.x): marching tetrahedra em Python puro, dobrada na 1ª zona
- ✅ **Série de convergência** pronta para rodar (corte ou malha k) e **script do Slurm** (`job.sh`), tudo num .zip
- ✅ **Monte Carlo** Ising/Heisenberg (2D/3D, FM/AFM, campo): M, χ, C, E × T e T_c estimada, no navegador;
  validado contra Onsager (Ising 2D) e T_c da literatura (Ising 3D, Heisenberg 3D)
- ✅ **Ajuste não linear** (Gaussiana, Lorentziana, Voigt, Curie-Weiss, Arrhenius, Bloch, fórmula livre) e
  **conversor de unidades**
- ✅ **Monte Carlo no navegador** com Wolff, modelo XY e redes triangular, favo de mel, ccc e cfc (T_c conferidas)
- ✅ **RASPA3** (adsorção de gases em zeólitas e MOFs): gera a entrada, roda aqui (raspalib) ou no cluster, e a
  isoterma sai pronta das saídas; **VAMPIRE** (temperatura de Curie): gera a entrada e lê a saída com T_c
- ⬜ Acompanhar a fila do cluster direto (hoje via importação do sacct); misturas de gases e Henry no RASPA3;
  histerese e Jᵢⱼ do TB2J no VAMPIRE; icet/smol, OpenMC, NetKet (conferir licenças)

