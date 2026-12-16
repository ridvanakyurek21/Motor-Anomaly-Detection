import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../theme.dart';
import '../widgets.dart';
import 'charts.dart';

class OverviewScreen extends StatelessWidget {
  final MotorScope ms;
  final void Function(int tab) goTo;
  const OverviewScreen({super.key, required this.ms, required this.goTo});

  @override
  Widget build(BuildContext context) {
    final p = ms.live;
    final s = p.sensors;
    final m = p.motor;
    return LayoutBuilder(
      builder: (context, box) {
        final wide = box.maxWidth >= 900;
        final cols = box.maxWidth >= 1200 ? 4 : (box.maxWidth >= 600 ? 3 : 2);
        final tiles = [
          SensorTile(
            icon: Icons.speed,
            label: 'Hız (PWM)',
            value: '${m.duty}',
            unit: '%',
            sub: s.rpmEst != null ? 'tahmini ${fmt(s.rpmEst, 0)} rpm (sanal takometre)' : 'motor duruyor',
            color: Pal.speed,
          ),
          SensorTile(
            icon: Icons.bolt,
            label: 'Motor akımı',
            value: fmt(s.currentMa, 0),
            unit: 'mA',
            color: Pal.current,
          ),
          SensorTile(
            icon: Icons.battery_charging_full,
            label: 'Besleme',
            value: fmt(s.voltageV, 2),
            unit: 'V',
            sub: s.voltageV != null && s.voltageV! < 11 ? '11 V altında!' : '12 V hattı (INA226)',
            color: Pal.voltage,
          ),
          SensorTile(
            icon: Icons.thermostat,
            label: 'Motor sıcaklığı',
            value: fmt(s.motorC),
            unit: '°C',
            sub: 'NTC',
            color: Pal.motorT,
          ),
          SensorTile(
            icon: Icons.vibration,
            label: 'Titreşim',
            value: s.vibration == null ? '—' : '×${fmt(s.vibration, 2)}',
            unit: '',
            sub: (p.message ?? '').startsWith('ADXL SANAL')
                ? 'Sanal ADXL · referansa göre'
                : 'kalibrasyona göre (ADXL345)',
            color: Pal.vib,
          ),
          SensorTile(
            icon: Icons.device_thermostat,
            label: 'Ortam',
            value: fmt(s.ambientC),
            unit: '°C',
            sub: 'nem %${fmt(s.humidity, 0)} · ${fmt(s.pressureHpa, 0)} hPa',
            color: Pal.ambientT,
          ),
        ];
        final grid = GridView.count(
          crossAxisCount: cols,
          shrinkWrap: true,
          physics: const NeverScrollableScrollPhysics(),
          mainAxisSpacing: 10,
          crossAxisSpacing: 10,
          childAspectRatio: cols == 2 ? 1.55 : 1.9,
          children: tiles,
        );
        final info = _InfoPanel(ms: ms, goTo: goTo);
        final mini = MiniCharts(ms: ms, onOpen: () => goTo(1));
        return ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 100),
          children: [
            StatusCard(p: p, connected: ms.connected, noServer: ms.server.isEmpty),
            if (wide)
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(flex: 3, child: Column(children: [const SectionTitle('Sensörler (anlık)'), grid, mini])),
                  const SizedBox(width: 16),
                  Expanded(flex: 2, child: info),
                ],
              )
            else ...[
              const SectionTitle('Sensörler (anlık)'),
              grid,
              mini,
              info,
            ],
          ],
        );
      },
    );
  }
}

class _InfoPanel extends StatelessWidget {
  final MotorScope ms;
  final void Function(int tab) goTo;
  const _InfoPanel({required this.ms, required this.goTo});

  @override
  Widget build(BuildContext context) {
    final p = ms.live;
    final m = p.motor;
    final active = ms.alarms.where((a) => a.active).toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SectionTitle('Motor'),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    _Dot(color: m.running ? Pal.ok : Pal.idle),
                    const SizedBox(width: 8),
                    Text(m.stateTr, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
                    const Spacer(),
                    TextButton.icon(
                      onPressed: () => goTo(3),
                      icon: const Icon(Icons.tune, size: 18),
                      label: const Text('Kontrol'),
                    ),
                  ],
                ),
                const SizedBox(height: 4),
                Text(
                  m.calibrated
                      ? 'Kalibrasyon: ${m.calibration ?? 'var'}'
                      : 'Kalibrasyon yok: izleme için önce kalibre edin',
                  style: const TextStyle(color: Pal.dim, fontSize: 13),
                ),
                Text(
                  m.monitored
                      ? 'AI + kural izlemesi açık (%${m.duty})'
                      : 'İzleme yalnız %40 / %60 / %80 hızlarında ve kalibrasyondan sonra',
                  style: const TextStyle(color: Pal.dim, fontSize: 13),
                ),
                if (p.message != null && p.message!.isNotEmpty) ...[
                  const SizedBox(height: 8),
                  Text(p.message!, style: const TextStyle(fontSize: 13.5)),
                ],
              ],
            ),
          ),
        ),
        if (p.quality.isNotEmpty) ...[
          const SectionTitle('Veri akışı'),
          Card(
            color: Color.lerp(Pal.panel, Pal.warn, 0.12),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'VERİ AKIŞI BOZUK (anomali değil)',
                    style: TextStyle(color: Pal.warn, fontWeight: FontWeight.w800),
                  ),
                  for (final q in p.quality)
                    Padding(padding: const EdgeInsets.only(top: 6), child: Text('• ${q.text}')),
                ],
              ),
            ),
          ),
        ],
        if (p.aiTop.isNotEmpty) ...[
          const SectionTitle('AI: en çok sapan özellikler'),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  for (final t in p.aiTop)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 3),
                      child: Text(t, style: const TextStyle(fontSize: 13)),
                    ),
                ],
              ),
            ),
          ),
        ],
        SectionTitle(
          'Alarmlar',
          trailing: TextButton(onPressed: () => goTo(2), child: Text('Tümü (${ms.alarms.length})')),
        ),
        if (ms.alarms.isEmpty)
          const Card(
            child: Padding(
              padding: EdgeInsets.all(14),
              child: Text('Bu oturumda alarm yok', style: TextStyle(color: Pal.dim)),
            ),
          )
        else
          for (final a in (active.isNotEmpty ? active : ms.alarms.take(2))) AlarmTile(a: a),
      ],
    );
  }
}

class _Dot extends StatelessWidget {
  final Color color;
  const _Dot({required this.color});
  @override
  Widget build(BuildContext context) => Container(
    width: 10,
    height: 10,
    decoration: BoxDecoration(color: color, shape: BoxShape.circle),
  );
}

class AlarmTile extends StatelessWidget {
  final Alarm a;
  const AlarmTile({super.key, required this.a});

  @override
  Widget build(BuildContext context) {
    final end = a.end;
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        color: a.active ? Color.lerp(Pal.panel, Pal.bad, 0.18) : null,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(a.active ? Icons.notifications_active : Icons.history, color: a.active ? Pal.bad : Pal.dim),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      a.names.join(' · '),
                      style: TextStyle(fontWeight: FontWeight.w800, color: a.active ? Pal.bad : Pal.text, fontSize: 15),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      '${clock(a.start)}${end != null ? ' – ${clock(end)} (${duration(end - a.start)})' : ' · SÜRÜYOR'}'
                      '${a.duty != null ? ' · hız %${a.duty}' : ''}',
                      style: mono.copyWith(color: Pal.dim, fontSize: 12.5),
                    ),
                    if (a.reason != null) ...[
                      const SizedBox(height: 6),
                      Text(a.reason!, style: const TextStyle(fontSize: 13)),
                    ],
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
