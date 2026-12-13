set datafile separator comma
set terminal pdfcairo size 7.0,2.7 font "Helvetica,9" enhanced
set output "/home/shubi/work/code/mtp/docs/figures/fig2_prediction.pdf"
set multiplot layout 1,2 margins 0.08,0.98,0.17,0.92 spacing 0.10
set border linewidth 0.6
set grid ytics lt 0 lc rgb "#dddddd"
set xrange [0:1]
set yrange [0:1]
set xtics 0,0.25,1
set ytics 0,0.25,1
set xlabel "False positive rate"
set ylabel "True positive rate"
set key bottom right font ",7" spacing 0.9
set title "(a) All test--mutant pairs" font ",9"
plot "/home/shubi/work/code/mtp/artifacts/revision_v7/roc_all_full.dat" using 1:2 with lines lw 1.8 lc rgb "#1f4e79" title "Full model (AUC 0.777)", \
     "/home/shubi/work/code/mtp/artifacts/revision_v7/roc_all_coverage.dat" using 1:2 with lines lw 1.8 lc rgb "#c55a11" title "Coverage only (AUC 0.754)", \
     x with lines lw 0.9 lc rgb "#888888" dt 2 title "Random"
unset title
set title "(b) Failing-test pairs" font ",9"
plot "/home/shubi/work/code/mtp/artifacts/revision_v7/roc_failing_full.dat" using 1:2 with lines lw 1.8 lc rgb "#1f4e79" title "Full model (AUC 0.264)", \
     "/home/shubi/work/code/mtp/artifacts/revision_v7/roc_failing_coverage.dat" using 1:2 with lines lw 1.8 lc rgb "#c55a11" title "Coverage only (AUC 0.595)", \
     x with lines lw 0.9 lc rgb "#888888" dt 2 title "Random"
unset multiplot
set datafile separator comma
set terminal pngcairo size 1600,620 font "Helvetica,16" enhanced
set output "/home/shubi/work/code/mtp/docs/figures/fig2_prediction.png"
set multiplot layout 1,2 margins 0.08,0.98,0.17,0.92 spacing 0.10
set border linewidth 0.8
set grid ytics lt 0 lc rgb "#dddddd"
set xrange [0:1]
set yrange [0:1]
set xtics 0,0.25,1
set ytics 0,0.25,1
set xlabel "False positive rate"
set ylabel "True positive rate"
set key bottom right font ",11" spacing 0.9
set title "(a) All test--mutant pairs" font ",14"
plot "/home/shubi/work/code/mtp/artifacts/revision_v7/roc_all_full.dat" using 1:2 with lines lw 2.4 lc rgb "#1f4e79" title "Full model (AUC 0.777)", \
     "/home/shubi/work/code/mtp/artifacts/revision_v7/roc_all_coverage.dat" using 1:2 with lines lw 2.4 lc rgb "#c55a11" title "Coverage only (AUC 0.754)", \
     x with lines lw 1.2 lc rgb "#888888" dt 2 title "Random"
unset title
set title "(b) Failing-test pairs" font ",14"
plot "/home/shubi/work/code/mtp/artifacts/revision_v7/roc_failing_full.dat" using 1:2 with lines lw 2.4 lc rgb "#1f4e79" title "Full model (AUC 0.264)", \
     "/home/shubi/work/code/mtp/artifacts/revision_v7/roc_failing_coverage.dat" using 1:2 with lines lw 2.4 lc rgb "#c55a11" title "Coverage only (AUC 0.595)", \
     x with lines lw 1.2 lc rgb "#888888" dt 2 title "Random"
unset multiplot
