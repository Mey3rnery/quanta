# Arquivos de terceiros usados nos testes

Arquivos reais de instrumentos, copiados sem alteração de projetos abertos, só para testar os leitores.
As licenças são compatíveis com a AGPL-3.0 do Quanta.

| Arquivos | Origem | Licença |
|---|---|---|
| `BT86.raw`, `BT86_.UXD`, `format1.raw`, `mjr9_59c.vms`, `specsxy_example.xy` | [xylib](https://github.com/wojdyr/xylib) (`samples/`) | LGPL-2.1 |
| `Ft-ir.spc`, `RAMAN.SPC`, `nir.spc`, `m_xyxy.spc` | [spc](https://github.com/rohanisaac/spc) (`test_data/`) | GPL-3.0 |
| `renishaw_test_spectrum.wdf`, `renishaw_test_linescan.wdf` | [RosettaSciIO](https://github.com/hyperspy/rosettasciio) (`rsciio/tests/data/renishaw/`) | GPL-3.0 |
| `test_dm_image_um_unit.dm3`, `test-1.dm4`, `test_stackbuilder_imagestack.dm3`, `test_loading_image_saved_with_DM.tif`, `test_loading_image_saved_with_imageJ_stack.tif`, `FEI-Helios-Ebeam-8bits.tif` | [RosettaSciIO](https://github.com/hyperspy/rosettasciio) (`rsciio/tests/data/tiff/`, `digitalmicrograph/`, `tiff_FEI_Helios.zip`) | GPL-3.0 |
| `table.fits`, `test0.fits` | [astropy](https://github.com/astropy/astropy) (`astropy/io/fits/tests/data/`) | BSD-3-Clause |
| `renishaw_test_map.wdf`, `fei_example_tem_stack.emd` | [RosettaSciIO](https://github.com/hyperspy/rosettasciio) (`rsciio/tests/data/renishaw/`, `emd/`) | GPL-3.0 |
| `CV_C01.mpr` | [galvani](https://codeberg.org/echemdata/galvani) (`tests/testdata/`), © 2010-2014 Christopher Kerr | CC-BY-4.0 |
| `MFI_SI.cif` | [RASPA3](https://github.com/iRASPA/RASPA3) (`examples/basic/10_mc_adsorption_co2_in_mfi/`) | MIT |

Os arquivos OPUS de teste do spectrochempy não estão aqui (sem licença declarada): o teste do OPUS monta um
arquivo sintético com a mesma estrutura.
