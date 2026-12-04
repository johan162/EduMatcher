# The templates use fontspec, which needs XeLaTeX; `make` already uses it.
# This covers direct latexmk runs (e.g. VS Code LaTeX Workshop, which passes
# -pdf and so selects $pdflatex).
$pdf_mode = 5;
$pdflatex = 'xelatex %O %S';
