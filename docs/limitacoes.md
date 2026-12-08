# Limitações conhecidas (para revisitar)

Lista viva: tudo o que foi feito "pela metade", simplificado ou não testado com dados reais entra aqui. Quando um
item for resolvido, apague a linha e registre no commit. Ordem: o que mais atrapalha o uso real vem primeiro.

## Monte Carlo (Ferramentas → Monte Carlo)

Três caminhos desde 08/12/2026: **rápido no navegador** (Ising, XY, Heisenberg em 6 redes, Metropolis ou Wolff;
T_c conferidas pelo cruzamento de Binder contra a literatura, dentro de ~1 %), **VAMPIRE** (magnetismo atomístico)
e **RASPA3** (adsorção). O dono do projeto quer que sirva a **vários tipos de cientistas** (quântica, estado sólido,
materiais, química, estatística). Falta:

- **RASPA3 (adsorção):**
  - conferido com dados reais só para metano em silicalita (0,64 mol/kg e 20 kJ/mol a 300 K e 1 bar, como na
    literatura). CO₂ em MOF não foi conferido contra experimento.
  - sem cargas no CIF, elas vêm do equilíbrio de cargas (QEq), que no teste com CO₂/MFI deu 3,4 mol/kg contra
    ~1,5-2 medidos: o app avisa e recomenda CIF com cargas (DDEC, REPEAT).
  - campo de força genérico: DREIDING (C, H, O, N, halogênios) + UFF (29 metais da tabela do RASPA2); faltam
    lantanídeos, alcalinos, Pd/Pt/Au etc. (o app diz quais faltam). Zeólitas com Al: sem os cátions.
  - só gás puro (sem misturas), só isoterma (sem Henry/Widom separado, sem calor por pressão no gráfico além da
    coluna, sem área superficial/volume de poro), sem estrutura flexível.
  - "Rodar aqui": no máximo 2 cálculos ao mesmo tempo no servidor; a lista vive na memória (reiniciar o servidor
    perde o acompanhamento, a pasta fica em `data_dir/jobs`). Sem fila, sem prioridade, sem limite por pessoa.
- **VAMPIRE:** não tem instalador pronto (precisa compilar, GPL-2): o app gera a entrada e o job.sh; roda aqui só
  se `vampire-serial` estiver no PATH (ou `QUANTA_VAMPIRE`). Só um material, troca isotrópica de primeiros vizinhos,
  só "curie-temperature" (falta histerese, dinâmica LLG, arquivo de célula com Jᵢⱼ do TB2J). Testado com uma saída
  real do VAMPIRE 7 (Co fcc): T_c ≈ 2700 K do modelo, β = 0,38.
- **Navegador:** sem barras de erro (binning/jackknife), autocorrelação, Binder entre vários L na própria tela,
  Potts/relógio/Blume-Capel, DM, dipolar, J1-J2, vidros de spin, kagome/pirocloro; Wolff só sem campo.
- **Ainda não usados (licenças a conferir antes):** icet/smol (cluster expansion de ligas), OpenMC (transporte de
  nêutrons), NetKet (quântico variacional), ALPS/ALF (Monte Carlo quântico).
- **Dinâmica:** Landau-Lifshitz-Gilbert, Monte Carlo cinético, MC de partículas (Lennard-Jones NVT/NPT).

## DFT e pós-processamento (seção 9)

- **phonopy:** a leitura do `band.yaml` foi testada só com arquivo sintético (a instalação do phonopy foi bloqueada
  pela permissão automática). Testar com um `band.yaml` real; ler também `total_dos.dat`/`projected_dos.dat`.
- **Fat bands:** QE só pelo `projwfc.x` rodado em cima das bandas; VASP só PROCAR colinear (não colinear e
  `LORBIT=11` com fase ignorados); no máximo 3 orbitais ao mesmo tempo; sem projeção por átomo individual (só
  por elemento), sem PROCAR de spin ↑/↓ testado.
- **Fônons:** sem leitura direta do `dynmat`/`.dyn` do ph.x nem do `phonopy.yaml` completo; sem modos (autovetores)
  animados; DOS de fônons só do matdyn.x; propriedades termodinâmicas (F, S, C_v) não calculadas.
- **Ópticas:** média xx/yy/zz como isotrópica; sem efeitos excitônicos (limitação do epsilon.x, avisada); VASP
  pega o primeiro bloco `dielectricfunction` (density-density); sem ε de BSE/GW.
- **Superfície de Fermi:** só `.bxsf`; grade com no máximo ~24 pontos por lado (decimada); triângulos que cruzam a
  borda da zona são dobrados pelo centro (bordas um pouco serrilhadas); sem cor por velocidade de Fermi nem
  por caráter orbital; spin ↑/↓ (dois arquivos do fs.x) não testado.
- **Visualizador 3D** (3Dmol.js para cristal e densidade, Three.js para zona de Brillouin e superfície de Fermi,
  desde 08/12/2026): só a célula do arquivo (sem supercélula, poliedros de coordenação, momentos magnéticos como
  setas); raios covalentes fixos definem ligações. Os rótulos dos pontos k aparecem mesmo atrás da superfície.
  - O botão de tela cheia foi conferido só simulando o layout no Chromium sem janela (que não entra em tela cheia de
    verdade); falta testar num navegador real. O fundo do 3D agora é a cor da página (antes transparente, branco
    em algumas placas de vídeo).
- **Densidade de carga / potencial** (.cube do pp.x, CHGCAR, PARCHG, AECCAR, ELFCAR, LOCPOT):
  - testado com .cube real do QE 7.2 (Si, integra 8,00 elétrons); os arquivos do VASP só com um CHGCAR montado à
    mão (sem VASP na máquina). CHGCAR com spin: só a primeira grade (total) é lida; a magnetização não.
  - no 3D a grade é reduzida para no máximo 80 pontos por eixo; a isosuperfície é cortada nas faces da célula
    (não repete a célula vizinha). Falta: corte 2D num plano, diferença de densidades (ρ_AB − ρ_A − ρ_B) entre
    dois arquivos, função trabalho tirada do LOCPOT, cubes de vários orbitais (só o primeiro).
- **Momentos magnéticos:** QE só colinear (não colinear / SOC: vetores não lidos); OUTCAR pega a última tabela.
- **Slurm:** o servidor não envia nem acompanha o job (só gera `job.sh`); PBS/SGE/LSF não suportados.
- **Massa efetiva:** só sem spin e com gap; massa só ao longo do caminho (não o tensor completo).
- **Antiferromagnetismo no gerador de inputs:** o parser de CIF guarda só o elemento, não o rótulo do sítio.
- **Simetria:** tolerância rígida (0,01 Å) — células levemente distorcidas ficam numa rede de simetria menor
  que a do pymatgen (intencional, mas pode confundir).

## Dados e medidas

- Leitores que faltam: Bruker .brml (sem arquivo de exemplo) e .raw v1/v2/v4 (só a v3 "RAW1.01" é lida),
  HDF5/NeXus e os outros da tabela do ROADMAP (seção 7).
- **Leitores por bibliotecas** (`data/bridge.py`, desde 08/12/2026): RosettaSciIO, astropy, fabio, gwyfile, galvani,
  brukeropus, h5py e Pillow. Os leitores feitos à mão ficaram como reserva quando a biblioteca recusa o arquivo.
  - Continuam com leitor próprio, por falta de biblioteca boa e instalável em todo lugar: DRX Bruker .raw/.uxd
    (o xylib não tem instalador para Python 3.13 nem para Mac), XPS VAMAS/SPECS (a conversão para energia de
    ligação é nossa), Galactic .spc, Nanonis .sxm/.dat (a nanonispy está abandonada e quebra com o numpy 2).
  - Testados com arquivos reais: DM3/DM4, TIFF (FEI, ImageJ, DM), Velox .emd, Renishaw (espectro, linha, mapa),
    BioLogic .mpr (voltametria), FITS. Testados só com arquivos gerados pelas próprias bibliotecas: Nanonis,
    Gwyddion, EDF/CBF (fabio), NeXus. Sem teste nenhum ainda: Bruker .bcf/.spx, JEOL, EDAX, TIA .ser, MRC, Horiba
    .xml, TriVista, DigitalSurf (a biblioteca lê; falta conferir como aparece aqui).
  - TIA: o .ser é lido sozinho; os metadados do .emi que vem junto não.
  - Mapas (Raman, EDS): aparecem a média, 8 espectros e a imagem de intensidade total; falta clicar num ponto do
    mapa para ver o espectro dele e mapear a área de um pico escolhido.
  - BioLogic: arquivos longos guardam 1 a cada n pontos no gráfico (limite de 400 mil números por dado).
  - OMNIC .spa e Bruker .brml: ainda sem leitor (só o SpectroChemPy lê .spa, e ele traz dependências demais).
- **Imagens:**
  - Fotos e imagens coloridas aparecem em cores; o cursor e o perfil de linha usam a luminância.
  - Os exemplos FEI da RosettaSciIO têm a imagem zerada (só a barra de dados): a escala foi conferida
    (512 px × 3,3724 µm = 1,73 mm, igual ao HFW impresso na barra), mas não uma imagem de MEV real com conteúdo.
  - Falta: FFT/difratograma e medida de distâncias interplanares, calibração manual da escala (quando o arquivo não
    tem), medir distância/ângulo/área, filtros (mediana, fundo), anotações, contagem de partículas, duas imagens lado
    a lado, exportar PNG com barra de escala, nivelamento de plano em STM/AFM, imagens 3D (tomografia).
- **XPS:** energia de ligação = hν − KE conferida em Kratos (VAMAS) e SPECS com picos conhecidos; outros fabricantes
  (Thermo, PHI) não conferidos. VAMAS com lista de inclusão de parâmetros ou eixo irregular não é lido. Falta o
  essencial da análise de XPS: fundo Shirley/Tougaard, ajuste de vários picos com vínculos (dubletos, razão de
  áreas), fatores de sensibilidade e quantificação atômica, correção de carregamento (C 1s em 284,8 eV).
- **SPC:** formato antigo (0x4D) e big-endian não lidos; arquivos com muitos espectros de eixos próprios (XYXY):
  só os 10 primeiros.
- **OPUS:** só o espectro principal (absorbância/transmitância, ou canal único); interferograma e fase ignorados;
  testado com arquivos reais do spectrochempy mas o teste automático usa arquivo sintético (licença dos exemplos).
- **FITS:** tabelas só com colunas numéricas escalares; espectro 1D só com WCS linear (CRVAL/CDELT); imagens
  e cubos aparecem como imagem/pilha, mas sem coordenadas do céu (só arcsec/pixel); arquivos comprimidos (.fz) não
  lidos.
- Ajuste não linear: sem vínculos (parâmetro fixo ou limitado), sem soma de vários picos de uma vez, sem
  subtração de fundo (Shirley/Tougaard para XPS).
- Dados não se ligam ainda a amostras, reservas ou entradas do caderno pela interface; sem gráfico dentro do caderno.

## Geral / infraestrutura

- **Inventário: GHS do PubChem** (08/12/2026): usa a primeira fonte com pictogramas (em geral o regulamento CLP
  europeu). Produtos sem classificação no PubChem (misturas, soluções diluídas) voltam sem GHS; o rótulo do frasco
  continua valendo mais. Se o item já tem GHS, a busca não sobrescreve.
- **Compatibilidade de armazenamento**: classes tiradas do GHS e, para ácido/base/cianeto, do **nome e fórmula** (palavras
  como "ácido", "hidróxido"). Não cobre todos os pares das tabelas completas (peróxidos orgânicos, pirofóricos à parte,
  gases comprimidos) e só compara itens no **mesmo local** (não olha armários vizinhos nem a prateleira de cima).
- **Importação de planilha**: só a primeira aba do .xlsx; .xls antigo e .ods não (salvar como .xlsx). Itens repetidos
  não são detectados (importar duas vezes duplica). Quantidade sem unidade vira "g" com aviso.
- **Pedidos e custos**: uma moeda só (R$); o consumo é valorizado pelo preço **atual** do item (o da última compra),
  inclusive usos anteriores à compra. Sem integração com sistemas de compras da universidade (SIPAC, SAP…); o nº do
  empenho/nota é só texto. O relatório não sai em PDF (só tela e CSV).
- **App no celular (PWA)** (08/12/2026): instalar exige HTTPS (ou localhost); num servidor de laboratório acessado por
  `http://192.168…` o navegador não oferece instalar. Sem internet o app abre, mas sem dados (nada é guardado para uso
  offline) e não há notificações push no celular (só o sino dentro do app e o e-mail). Testado só no Chromium sem
  janela (manifesto e service worker servidos); falta testar instalando num Android e num iPhone de verdade.
- **Menções**: `@usuario` precisa do nome de usuário exato (o menu sugere); menção dentro de entrada só avisa quem
  é citado pela primeira vez naquela entrada. Comentários não têm edição (só apagar) nem respostas em fio.
- **Limite de tentativas de login** (08/12/2026): o contador fica na memória do processo; reiniciar o servidor zera,
  e com vários processos (vários workers) cada um conta separado. Atrás de proxy reverso, o endereço visto é o do
  proxy (falta ler `X-Forwarded-For` de proxies confiáveis), então o limite por endereço vira um limite geral.
- **Backup** (08/12/2026): cópia completa a cada vez (sem incremental), então com muitos anexos o .zip fica grande e
  7 cópias ocupam 7× o espaço. Só SQLite pela interface (PostgreSQL: pg_dump). Restaurar só pelo terminal, com o
  servidor parado (de propósito: restaurar com gente usando perderia o que foi feito no meio). Não envia o backup
  para outro lugar sozinho (nuvem, outro disco); o backup inclui o `secret.key`, então quem tiver o arquivo lê as
  senhas de e-mail guardadas.
- **Verificação em duas etapas**: só TOTP (aplicativo autenticador). Sem chaves físicas (WebAuthn/passkeys) nem
  código por e-mail. O admin não é obrigado a usar; não há regra "todos os admins precisam de 2FA".

- Módulos novos não foram reverificados no **PostgreSQL** (só SQLite nos testes).
- `/opt/qe/qe-7.2/bin/pw.x` na máquina do usuário depende de links do MKL criados à mão (precisa de sudo).
- App desktop (Tauri), Google Drive/OneDrive, OAuth da Microsoft para e-mail, federação de seminários e
  inventário: ainda não começados (ver CLAUDE.md e ROADMAP).

## Caderno: editor de blocos (BlockNote)

- O Markdown guardado junto (para busca, exportação e hash legível) é gerado pelo BlockNote e é "com perdas":
  cores, alinhamento e colunas somem nele; o documento completo fica no JSON dos blocos (também no hash).
- O gráfico dentro da entrada mostra o dado **como ele está agora** (se o dado mudar de eixo, o gráfico da
  entrada muda junto); falta "congelar" uma cópia no momento da assinatura. Dados privados de outra pessoa
  aparecem como "sem acesso".
- Imagens e arquivos colados no editor vão para `notebook_files`; a verificação da cadeia ainda não confere se esses
  arquivos continuam íntegros (só os anexos clássicos são conferidos).
- Fórmula no texto: só pelo menu "/" (digitar `$x$` direto não vira fórmula ainda).
- **Assinaturas** (08/12/2026): assinatura eletrônica simples (senha + 2FA, presa ao hash da revisão), não assinatura
  digital com certificado (ICP-Brasil, PAdES). Editar depois de assinar é permitido (cria revisão nova não assinada,
  com aviso); não há "travar" a entrada. O servidor confere que o carimbo de tempo é do hash certo, mas não valida a
  cadeia de certificados da autoridade (isso se faz com `openssl ts -verify`). Carimbo só com `QUANTA_TSA_URL`
  configurado pelo administrador (nada é enviado para fora por padrão); se o serviço falhar, assina sem carimbo e avisa.
  A testemunha assina a revisão em que foi chamada, mesmo que já exista uma mais nova.
- Citações com `@` (08/12/2026): o nome mostrado é o do momento da citação (se a amostra for renomeada, a entrada
  mantém o nome antigo, de propósito: faz parte da revisão assinada). Só a revisão atual conta para "Citado no
  caderno"; uma citação removida numa revisão nova some da lista. Menção de pessoas (`@fulano` avisando) ainda não.
  A busca do `@` mostra no máximo 6 de cada tipo; reservas sem texto digitado: só as suas dos últimos 60 dias.
  Equipamentos de laboratórios parceiros (federação) não podem ser citados.
- Converter uma entrada antiga em Markdown para blocos: fórmulas, tabelas e listas passam; HTML cru e notas de
  rodapé não.
- Modelos: dá para criar, compartilhar e excluir; para **editar** um modelo hoje se cria uma entrada a partir dele,
  muda e salva como modelo de novo (fica um novo; o antigo se exclui no seletor).
- Na leitura, listas vazias do modelo mostram o texto de exemplo "Lista" em cinza.
- Sem edição simultânea por duas pessoas (o BlockNote suporta via Yjs; fica para a sincronização do app desktop).
- Menções `@amostra-12` / `#equip-xrd` dentro do texto ainda não existem.
