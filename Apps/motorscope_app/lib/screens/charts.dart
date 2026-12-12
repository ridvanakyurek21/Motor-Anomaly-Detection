import 'dart:math' as math;

import 'package:fl_chart/fl_chart.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../theme.dart';
import '../widgets.dart';

class Series {
  final String name, unit;
  final Color color;
  final double? Function(Point p) value;
  const Series(this.name, this.unit, this.color, this.value);
}

class ChartSpec {
  final String title;
  final List<Series> series;
  final double? minY, maxY;
  final double? limit; // dashed reference line (alarm threshold)
  final String? limitLabel;
  const ChartSpec(this.title, this.series, {this.minY, this.maxY, this.limit, this.limitLabel});
}

final charts = <ChartSpec>[
  ChartSpec('Motor akımı', [Series('akım', 'mA', Pal.current, (p) => p.currentMa)], minY: 0),
  ChartSpec(
    'Titreşim (kalibrasyona oranı)',
    [Series('titreşim', '×', Pal.vib, (p) => p.vibration)],
    minY: 0,
    limit: 2.0,
    limitLabel: '×2 alarm',
  ),
  ChartSpec('Sıcaklık', [
    Series('motor (NTC)', '°C', Pal.motorT, (p) => p.motorC),
    Series('ortam (BME280)', '°C', Pal.ambientT, (p) => p.ambientC),
  ]),
  ChartSpec('AI sapma puanı', [Series('AI', '%', Pal.ai, (p) => p.ai)], minY: 0, limit: 100, limitLabel: 'eşik'),
  ChartSpec(
    'Besleme gerilimi',
    [Series('gerilim', 'V', Pal.voltage, (p) => p.voltageV)],
    limit: 11.0,
    limitLabel: '11 V',
  ),
  ChartSpec('Hız', [
    Series('PWM', '%', Pal.speed, (p) => p.duty.toDouble()),
    Series('tahmini rpm', 'rpm', Pal.accent, (p) => p.rpmEst),
  ], minY: 0),
];

class ChartsScreen extends StatefulWidget {
  final MotorScope ms;
  const ChartsScreen({super.key, required this.ms});

  @override
  State<ChartsScreen> createState() => _ChartsScreenState();
}

class _ChartsScreenState extends State<ChartsScreen> {
  int windowS = 120;

  @override
  Widget build(BuildContext context) {
    final pts = widget.ms.points;
    final now = pts.isEmpty ? DateTime.now().millisecondsSinceEpoch : pts.last.t;
    final from = now - windowS * 1000;
    final shown = pts.where((p) => p.t >= from).toList();
    return LayoutBuilder(
      builder: (context, box) {
        final cols = box.maxWidth >= 1100 ? 3 : (box.maxWidth >= 700 ? 2 : 1);
        return ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 100),
          children: [
            Row(
              children: [
                const Expanded(
                  child: Text('Canlı grafikler', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
                ),
                SegmentedButton<int>(
                  segments: const [
                    ButtonSegment(value: 60, label: Text('1 dk')),
                    ButtonSegment(value: 120, label: Text('2 dk')),
                    ButtonSegment(value: 300, label: Text('5 dk')),
                    ButtonSegment(value: 600, label: Text('10 dk')),
                  ],
                  selected: {windowS},
                  showSelectedIcon: false,
                  onSelectionChanged: (s) => setState(() => windowS = s.first),
                ),
              ],
            ),
            const SizedBox(height: 12),
            const Text('Durum şeridi', style: TextStyle(color: Pal.dim, fontSize: 12)),
            const SizedBox(height: 4),
            StatusStrip(points: shown, fromMs: from, toMs: now),
            const SizedBox(height: 4),
            const _Legend(),
            const SizedBox(height: 8),
            Wrap(
              spacing: 12,
              runSpacing: 12,
              children: [
                for (final c in charts)
                  SizedBox(
                    width: (box.maxWidth - 32 - 12 * (cols - 1)) / cols,
                    child: LiveChart(spec: c, points: shown, fromMs: from, toMs: now),
                  ),
              ],
            ),
            const SizedBox(height: 10),
            const Text(
              'Grafikler sunucunun belleğindeki son 10 dakikadır; geçmiş kaydı tutulmaz. Titreşim ve AI puanı yalnız '
              'izlenen hızlarda (%40/60/80, kalibrasyondan sonra) hesaplanır.',
              style: TextStyle(color: Pal.dim, fontSize: 12),
            ),
          ],
        );
      },
    );
  }
}

class _Legend extends StatelessWidget {
  const _Legend();
  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 14,
    children: [
      for (final (c, t) in [(Pal.ok, 'normal'), (Pal.warn, 'olası'), (Pal.bad, 'anomali'), (Pal.idle, 'izleme yok')])
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 10,
              height: 10,
              decoration: BoxDecoration(color: c, borderRadius: BorderRadius.circular(2)),
            ),
            const SizedBox(width: 4),
            Text(t, style: const TextStyle(color: Pal.dim, fontSize: 12)),
          ],
        ),
    ],
  );
}

class LiveChart extends StatelessWidget {
  final ChartSpec spec;
  final List<Point> points;
  final int fromMs, toMs;
  final double height;
  const LiveChart({
    super.key,
    required this.spec,
    required this.points,
    required this.fromMs,
    required this.toMs,
    this.height = 170,
  });

  @override
  Widget build(BuildContext context) {
    final last = points.isEmpty ? null : points.last;
    double x(Point p) => (p.t - toMs) / 1000.0;
    final bars = <LineChartBarData>[];
    var lo = double.infinity, hi = -double.infinity;
    for (final s in spec.series) {
      final spots = <FlSpot>[];
      for (final p in points) {
        final v = s.value(p);
        if (v == null) {
          if (spots.isNotEmpty && spots.last != FlSpot.nullSpot) spots.add(FlSpot.nullSpot);
          continue;
        }
        lo = math.min(lo, v);
        hi = math.max(hi, v);
        spots.add(FlSpot(x(p), v));
      }
      bars.add(
        LineChartBarData(
          spots: spots,
          color: s.color,
          barWidth: 2,
          isCurved: false,
          dotData: const FlDotData(show: false),
          belowBarData: spec.series.length == 1
              ? BarAreaData(show: true, color: s.color.withValues(alpha: 0.10))
              : BarAreaData(show: false),
        ),
      );
    }
    if (!lo.isFinite) {
      lo = 0;
      hi = 1;
    }
    if (spec.limit != null && hi > spec.limit! * 0.6) hi = math.max(hi, spec.limit! * 1.05);
    final pad = math.max((hi - lo) * 0.12, hi.abs() * 0.02 + 0.01);
    final minY = spec.minY ?? lo - pad;
    final maxY = spec.maxY ?? hi + pad;
    final minX = (fromMs - toMs) / 1000.0;
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 12, 14, 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(spec.title, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
                ),
                for (final s in spec.series)
                  Padding(
                    padding: const EdgeInsets.only(left: 10),
                    child: Text(
                      last == null ? '—' : '${fmt(s.value(last), s.unit == 'V' || s.unit == '×' ? 2 : 1)} ${s.unit}',
                      style: mono.copyWith(color: s.color, fontWeight: FontWeight.w700, fontSize: 13),
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 8),
            SizedBox(
              height: height,
              child: LineChart(
                LineChartData(
                  minX: minX,
                  maxX: 0,
                  minY: minY,
                  maxY: maxY <= minY ? minY + 1 : maxY,
                  lineBarsData: bars,
                  clipData: const FlClipData.all(),
                  gridData: FlGridData(
                    drawVerticalLine: false,
                    getDrawingHorizontalLine: (_) => const FlLine(color: Pal.line, strokeWidth: 0.6),
                  ),
                  borderData: FlBorderData(show: false),
                  extraLinesData: spec.limit == null
                      ? const ExtraLinesData()
                      : ExtraLinesData(
                          horizontalLines: [
                            HorizontalLine(
                              y: spec.limit!,
                              color: Pal.bad.withValues(alpha: 0.7),
                              strokeWidth: 1,
                              dashArray: [5, 4],
                              label: HorizontalLineLabel(
                                show: true,
                                alignment: Alignment.topLeft,
                                style: const TextStyle(color: Pal.bad, fontSize: 10),
                                labelResolver: (_) => spec.limitLabel ?? '',
                              ),
                            ),
                          ],
                        ),
                  titlesData: FlTitlesData(
                    topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                    rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                    leftTitles: AxisTitles(
                      sideTitles: SideTitles(
                        showTitles: true,
                        reservedSize: 42,
                        getTitlesWidget: (v, meta) => (v == meta.max || v == meta.min)
                            ? const SizedBox.shrink()
                            : Text(
                                fmt(v, (meta.max - meta.min) < 5 ? 1 : 0),
                                style: const TextStyle(color: Pal.dim, fontSize: 10),
                              ),
                      ),
                    ),
                    bottomTitles: AxisTitles(
                      sideTitles: SideTitles(
                        showTitles: true,
                        reservedSize: 20,
                        interval: _tick(-minX),
                        getTitlesWidget: (v, meta) => v == meta.min
                            ? const SizedBox.shrink()
                            : Text(
                                v == 0 ? 'şimdi' : '${v.round()} s',
                                style: const TextStyle(color: Pal.dim, fontSize: 10),
                              ),
                      ),
                    ),
                  ),
                  lineTouchData: LineTouchData(
                    touchTooltipData: LineTouchTooltipData(
                      getTooltipColor: (_) => Pal.panel2,
                      getTooltipItems: (spots) => [
                        for (final s in spots)
                          LineTooltipItem(
                            '${fmt(s.y, 2)} ${spec.series[s.barIndex].unit}  (${s.x.round()} s)',
                            TextStyle(color: spec.series[s.barIndex].color, fontSize: 12),
                          ),
                      ],
                    ),
                  ),
                ),
                duration: Duration.zero,
              ),
            ),
          ],
        ),
      ),
    );
  }

  static double _tick(double span) => span <= 60 ? 15 : (span <= 120 ? 30 : (span <= 300 ? 60 : 120));
}

/// Two small charts on the overview page.
class MiniCharts extends StatelessWidget {
  final MotorScope ms;
  final VoidCallback onOpen;
  const MiniCharts({super.key, required this.ms, required this.onOpen});

  @override
  Widget build(BuildContext context) {
    final pts = ms.points;
    final now = pts.isEmpty ? DateTime.now().millisecondsSinceEpoch : pts.last.t;
    final from = now - 60 * 1000;
    final shown = pts.where((p) => p.t >= from).toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SectionTitle(
          'Son 1 dakika',
          trailing: TextButton(onPressed: onOpen, child: const Text('Tüm grafikler')),
        ),
        StatusStrip(points: shown, fromMs: from, toMs: now),
        const SizedBox(height: 10),
        LayoutBuilder(
          builder: (context, box) {
            final two = box.maxWidth >= 560;
            final a = LiveChart(spec: charts[0], points: shown, fromMs: from, toMs: now, height: 120);
            final b = LiveChart(spec: charts[3], points: shown, fromMs: from, toMs: now, height: 120);
            return two
                ? Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(child: a),
                      const SizedBox(width: 10),
                      Expanded(child: b),
                    ],
                  )
                : Column(children: [a, const SizedBox(height: 10), b]);
          },
        ),
      ],
    );
  }
}
