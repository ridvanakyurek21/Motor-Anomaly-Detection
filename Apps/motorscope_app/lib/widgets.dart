import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'theme.dart';

String fmt(double? v, [int digits = 1]) => v == null ? '—' : v.toStringAsFixed(digits).replaceAll('.', ',');

String clock(int ms) {
  final d = DateTime.fromMillisecondsSinceEpoch(ms);
  String two(int x) => x.toString().padLeft(2, '0');
  return '${two(d.hour)}:${two(d.minute)}:${two(d.second)}';
}

String duration(int ms) {
  final s = (ms / 1000).round();
  return s < 60 ? '$s s' : '${s ~/ 60} dk ${s % 60} s';
}

/// Big status card: NORMAL / OLASI / ANOMALİ with names, reasons and yellow hints.
class StatusCard extends StatelessWidget {
  final LivePacket p;
  final bool connected, noServer;
  const StatusCard({super.key, required this.p, required this.connected, this.noServer = false});

  @override
  Widget build(BuildContext context) {
    final status = connected ? p.status : 'idle';
    final c = Pal.status(status);
    final title = !connected
        ? 'BAĞLANTI YOK'
        : p.motor.state == 'calibrating'
        ? 'KALİBRASYON'
        : status == 'idle'
        ? (p.motor.running ? (p.motor.monitored ? 'VERİ BEKLENİYOR' : 'İZLENMİYOR') : 'MOTOR DURUYOR')
        : p.statusTr;
    final names = [for (final l in p.labels) l.name];
    final subtitle = !connected
        ? (noServer ? 'Ayarlar sekmesinden sunucu adresini girin' : 'Sunucuya ulaşılamıyor')
        : names.isNotEmpty
        ? names.join(' · ')
        : status == 'suspect'
        ? [for (final s in p.suspect) s.name, if (p.suspect.isEmpty) 'AI normal davranıştan sapma görüyor'].join(' · ')
        : status == 'normal'
        ? 'Motor kalibrasyondaki normal davranışında'
        : (p.message ?? '');
    return AnimatedContainer(
      duration: const Duration(milliseconds: 300),
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: Color.lerp(Pal.panel, c, 0.16),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: c.withValues(alpha: 0.7), width: 1.5),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                switch (status) {
                  'normal' => Icons.check_circle,
                  'suspect' => Icons.error_outline,
                  'anomaly' => Icons.warning_amber_rounded,
                  _ => Icons.pause_circle_outline,
                },
                color: c,
                size: 34,
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: TextStyle(fontSize: 26, fontWeight: FontWeight.w800, color: c, letterSpacing: 1),
                    ),
                    if (subtitle.isNotEmpty)
                      Text(
                        subtitle,
                        style: const TextStyle(fontSize: 15, color: Pal.text, fontWeight: FontWeight.w600),
                      ),
                  ],
                ),
              ),
              if (connected && p.aiPct != null) _AiGauge(pct: p.aiPct!, partial: p.aiPartial),
            ],
          ),
          for (final r in p.reasons.entries)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text('• ${r.value}', style: const TextStyle(color: Pal.text, fontSize: 13.5)),
            ),
          for (final h in p.hints)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Icon(Icons.lightbulb_outline, size: 16, color: Pal.warn),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text('${h.name}: ${h.text}', style: const TextStyle(color: Pal.warn, fontSize: 13.5)),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _AiGauge extends StatelessWidget {
  final double pct;
  final bool partial;
  const _AiGauge({required this.pct, required this.partial});

  @override
  Widget build(BuildContext context) {
    final v = (pct / 150).clamp(0.0, 1.0);
    final c = pct >= 100 ? Pal.bad : (pct >= 70 ? Pal.warn : Pal.ok);
    return Tooltip(
      message: 'AI sapma puanı: eşiğin %${pct.round()}\'i (100 = alarm eşiği)${partial ? ', kısmi' : ''}',
      child: SizedBox(
        width: 64,
        height: 64,
        child: Stack(
          alignment: Alignment.center,
          children: [
            SizedBox.expand(
              child: CircularProgressIndicator(
                value: v,
                strokeWidth: 6,
                color: c,
                backgroundColor: Pal.line,
                strokeCap: StrokeCap.round,
              ),
            ),
            Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text('${pct.round()}', style: mono.copyWith(fontSize: 17, fontWeight: FontWeight.w800)),
                const Text('AI', style: TextStyle(fontSize: 10, color: Pal.dim)),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class SensorTile extends StatelessWidget {
  final IconData icon;
  final String label, value, unit;
  final String? sub;
  final Color color;
  const SensorTile({
    super.key,
    required this.icon,
    required this.label,
    required this.value,
    required this.unit,
    this.sub,
    this.color = Pal.accent,
  });

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              children: [
                Icon(icon, size: 16, color: color),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    label,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(color: Pal.dim, fontSize: 12.5),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Row(
              crossAxisAlignment: CrossAxisAlignment.baseline,
              textBaseline: TextBaseline.alphabetic,
              children: [
                Flexible(
                  child: Text(
                    value,
                    overflow: TextOverflow.ellipsis,
                    style: mono.copyWith(fontSize: 24, fontWeight: FontWeight.w700),
                  ),
                ),
                const SizedBox(width: 4),
                Text(unit, style: const TextStyle(color: Pal.dim, fontSize: 13)),
              ],
            ),
            if (sub != null)
              Text(
                sub!,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(color: Pal.dim, fontSize: 11.5),
              ),
          ],
        ),
      ),
    );
  }
}

/// Always-visible emergency stop.  No PIN.
class EstopButton extends StatelessWidget {
  final MotorScope ms;
  final bool compact;
  const EstopButton({super.key, required this.ms, this.compact = false});

  @override
  Widget build(BuildContext context) {
    Future<void> press() async {
      HapticFeedback.heavyImpact();
      final r = await ms.emergencyStop();
      if (context.mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(r.message), backgroundColor: r.ok ? Pal.panel2 : Pal.bad));
      }
    }

    return FilledButton.icon(
      onPressed: press,
      style: FilledButton.styleFrom(
        backgroundColor: Pal.bad,
        foregroundColor: Colors.white,
        padding: EdgeInsets.symmetric(horizontal: compact ? 14 : 22, vertical: compact ? 10 : 18),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        textStyle: TextStyle(fontWeight: FontWeight.w900, fontSize: compact ? 14 : 17, letterSpacing: 1),
      ),
      icon: Icon(Icons.dangerous, size: compact ? 20 : 26),
      label: const Text('ACİL DURDUR'),
    );
  }
}

/// Coloured strip of the status over the chart window (green / yellow / red / grey).
class StatusStrip extends StatelessWidget {
  final List<Point> points;
  final int fromMs, toMs;
  const StatusStrip({super.key, required this.points, required this.fromMs, required this.toMs});

  @override
  Widget build(BuildContext context) => SizedBox(
    height: 10,
    child: CustomPaint(painter: _StripPainter(points, fromMs, toMs), size: Size.infinite),
  );
}

class _StripPainter extends CustomPainter {
  final List<Point> points;
  final int from, to;
  _StripPainter(this.points, this.from, this.to);

  @override
  void paint(Canvas canvas, Size size) {
    final rr = RRect.fromRectAndRadius(Offset.zero & size, const Radius.circular(5));
    canvas.save();
    canvas.clipRRect(rr);
    canvas.drawRect(Offset.zero & size, Paint()..color = Pal.panel2);
    final span = math.max(1, to - from);
    for (var i = 0; i < points.length; i++) {
      final p = points[i];
      if (p.t < from) continue;
      final next = i + 1 < points.length ? points[i + 1].t : p.t + 500;
      final x0 = (p.t - from) / span * size.width;
      if (x0 >= size.width) break;
      final x1 = math.min(math.max((next - from) / span * size.width, x0 + 0.5), size.width);
      canvas.drawRect(Rect.fromLTRB(x0, 0, x1, size.height), Paint()..color = Pal.status(p.status));
    }
    canvas.restore();
  }

  @override
  bool shouldRepaint(_StripPainter old) => true;
}

class SectionTitle extends StatelessWidget {
  final String text;
  final Widget? trailing;
  const SectionTitle(this.text, {super.key, this.trailing});

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(2, 18, 2, 10),
    child: Row(
      children: [
        Expanded(
          child: Text(
            text.toUpperCase(),
            style: const TextStyle(color: Pal.dim, fontSize: 12, fontWeight: FontWeight.w700, letterSpacing: 1.2),
          ),
        ),
        ?trailing,
      ],
    ),
  );
}
