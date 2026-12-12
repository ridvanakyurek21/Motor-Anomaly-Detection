import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../theme.dart';
import 'overview.dart';

class AlarmsScreen extends StatelessWidget {
  final MotorScope ms;
  const AlarmsScreen({super.key, required this.ms});

  @override
  Widget build(BuildContext context) {
    final p = ms.live;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 100),
      children: [
        const Text('Alarmlar ve anomaliler', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
        const SizedBox(height: 4),
        const Text(
          'Kırmızı: anomali (fizik kuralı veya AI). Sarı: olası sorun / ipucu, alarm sayılmaz. Liste yalnız bu '
          'sunucu çalıştığı sürece tutulur.',
          style: TextStyle(color: Pal.dim, fontSize: 12.5),
        ),
        const SizedBox(height: 14),
        if (p.hints.isNotEmpty || p.suspect.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Card(
              color: Color.lerp(Pal.panel, Pal.warn, 0.12),
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      'ŞU AN: OLASI SORUN',
                      style: TextStyle(color: Pal.warn, fontWeight: FontWeight.w800),
                    ),
                    for (final s in p.suspect)
                      Padding(padding: const EdgeInsets.only(top: 6), child: Text('• ${s.name}')),
                    for (final h in p.hints)
                      Padding(padding: const EdgeInsets.only(top: 6), child: Text('• ${h.name}: ${h.text}')),
                  ],
                ),
              ),
            ),
          ),
        if (ms.alarms.isEmpty)
          const Card(
            child: Padding(
              padding: EdgeInsets.all(28),
              child: Column(
                children: [
                  Icon(Icons.verified, color: Pal.ok, size: 40),
                  SizedBox(height: 8),
                  Text('Bu oturumda anomali yok'),
                ],
              ),
            ),
          )
        else
          for (final a in ms.alarms) AlarmTile(a: a),
      ],
    );
  }
}
