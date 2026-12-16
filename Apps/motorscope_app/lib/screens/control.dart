import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../theme.dart';
import '../widgets.dart';

class ControlScreen extends StatefulWidget {
  final MotorScope ms;
  const ControlScreen({super.key, required this.ms});

  @override
  State<ControlScreen> createState() => _ControlScreenState();
}

class _ControlScreenState extends State<ControlScreen> {
  double target = 40;
  int seconds = 30;
  bool sending = false;

  MotorScope get ms => widget.ms;

  Future<void> run(Future<CommandResult> Function() f) async {
    setState(() => sending = true);
    final r = await f();
    if (!mounted) return;
    setState(() => sending = false);
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(r.message.isEmpty ? (r.ok ? 'tamam' : 'reddedildi') : r.message),
        backgroundColor: r.ok ? Pal.panel2 : Pal.bad,
      ),
    );
  }

  Future<void> calibrate() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Kalibrasyon'),
        scrollable: true,
        content: Text(
          '%40 → %60 → %80 · Her hızda $seconds saniye. Toplam yaklaşık ${3 * seconds + 2} sn. Veri eksikse her adım 10 sn uzayabilir.\n\n'
          'Motor sabit ve yüksüz olmalı. Motora dokunmayın, uygulama açık kalsın. Başarılı olursa yeni ortam ve hız referansları kaydedilir.',
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Vazgeç')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Başlat')),
        ],
      ),
    );
    if (ok == true) run(() => ms.command('calibrate', calSeconds: seconds));
  }

  @override
  Widget build(BuildContext context) {
    final m = ms.live.motor;
    final cal = m.state == 'calibrating';
    final usable = ms.connected && !['connecting', 'error'].contains(m.state);
    final canCmd = usable && ms.hasControl && !sending;
    final monitoredTarget = const [40, 60, 80].contains(target.round());
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 100),
      children: [
        const Text('Motor kontrolü', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text('Durum', style: TextStyle(color: Pal.dim, fontSize: 12)),
                      Text(
                        ms.connected ? m.stateTr : 'BAĞLANTI YOK',
                        style: TextStyle(
                          fontSize: 22,
                          fontWeight: FontWeight.w800,
                          color: m.state == 'error' ? Pal.bad : (m.running ? Pal.ok : Pal.text),
                        ),
                      ),
                      if (ms.live.message != null)
                        Text(ms.live.message!, style: const TextStyle(color: Pal.dim, fontSize: 12.5)),
                    ],
                  ),
                ),
                const SizedBox(width: 12),
                Column(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    const Text('Hız', style: TextStyle(color: Pal.dim, fontSize: 12)),
                    Text('%${m.duty}', style: mono.copyWith(fontSize: 30, fontWeight: FontWeight.w800)),
                    if (ms.live.sensors.rpmEst != null)
                      Text(
                        '~${fmt(ms.live.sensors.rpmEst, 0)} rpm',
                        style: const TextStyle(color: Pal.dim, fontSize: 12),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        if (!ms.hasControl) _PinCard(ms: ms) else _UnlockedBar(ms: ms),
        if (ms.mode == 'emulator')
          Card(
            color: Color.lerp(Pal.panel, Pal.accent, 0.08),
            child: const Padding(
              padding: EdgeInsets.all(14),
              child: Text(
                'KART EMÜLATÖRÜ: gerçek kart yok. Gerçek firmware durum makinesi ve UART protokolü PC\'de '
                'çalışıyor, sensör verisi kayıtlı oturumlardan. Kartsız prova içindir.',
                style: TextStyle(color: Pal.dim, fontSize: 12.5),
              ),
            ),
          ),
        if (ms.virtual) ...[
          const SectionTitle('Sanal motor: senaryo'),
          Card(
            color: Color.lerp(Pal.panel, Pal.accent, 0.08),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Gerçek motor yok: eski kayıtlardan sanal motor. Hız komutu o hızın gerçek kayıt parçasını '
                    'oynatır; AI ve kurallar canlıdaki gibi karar verir.',
                    style: TextStyle(color: Pal.dim, fontSize: 12.5),
                  ),
                  const SizedBox(height: 10),
                  if (ms.scenarios.isEmpty) const Text('kayıtlar hazırlanıyor…'),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (final sc in ms.scenarios)
                        ChoiceChip(
                          label: Text(sc.name),
                          selected: m.scenario == sc.id,
                          onSelected: canCmd ? (_) => run(() => ms.command('scenario', scenario: sc.id)) : null,
                        ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ],
        const SectionTitle('Hız'),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Wrap(
                  crossAxisAlignment: WrapCrossAlignment.center,
                  runSpacing: 4,
                  children: [
                    Text('Hedef %${target.round()}', style: mono.copyWith(fontSize: 18, fontWeight: FontWeight.w700)),
                    for (final d in const [40, 60, 80])
                      Padding(
                        padding: const EdgeInsets.only(left: 8),
                        child: ChoiceChip(
                          label: Text('%$d'),
                          selected: target.round() == d,
                          onSelected: canCmd && !cal ? (_) => setState(() => target = d.toDouble()) : null,
                        ),
                      ),
                  ],
                ),
                Slider(
                  value: target,
                  min: 20,
                  max: 100,
                  divisions: 16,
                  label: '%${target.round()}',
                  onChanged: canCmd && !cal ? (v) => setState(() => target = v) : null,
                ),
                if (!monitoredTarget)
                  const Text(
                    'Bu hızda yalnız sensör değerleri gösterilir; AI/kural izlemesi %40, %60, %80 hızlarında.',
                    style: TextStyle(color: Pal.warn, fontSize: 12.5),
                  ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 10,
                  runSpacing: 10,
                  children: [
                    FilledButton.icon(
                      onPressed: canCmd && !cal
                          ? () => run(() => ms.command(m.running ? 'speed' : 'start', duty: target.round()))
                          : null,
                      icon: Icon(m.running ? Icons.sync : Icons.play_arrow),
                      label: Text(m.running ? 'Hızı uygula' : 'Başlat'),
                      style: FilledButton.styleFrom(
                        backgroundColor: Pal.ok,
                        foregroundColor: Colors.black,
                        padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 16),
                      ),
                    ),
                    OutlinedButton.icon(
                      onPressed: () =>
                          run(() => ms.command('stop')), // never blocked: not by a pending command, not offline
                      icon: const Icon(Icons.stop),
                      label: const Text('Durdur'),
                      style: OutlinedButton.styleFrom(
                        padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 16),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
        if (!ms.virtual) const SectionTitle('Kalibrasyon (AI normal davranışı öğrenir)'),
        if (!ms.virtual)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    cal
                        ? 'Şu an %${m.duty} · Motora dokunmayın'
                        : m.calibrated
                        ? 'Mevcut kalibrasyon: ${m.calibration}'
                        : 'Kalibrasyon yok. İzleme için önce kalibre edin.',
                    style: TextStyle(color: cal ? Pal.warn : Pal.text),
                  ),
                  const SizedBox(height: 4),
                  const Text(
                    'Ortam, montaj veya sensör yeri değiştiyse yeniden kalibre edin.',
                    style: TextStyle(color: Pal.dim, fontSize: 12.5),
                  ),
                  const SizedBox(height: 10),
                  const Text('%40  →  %60  →  %80', style: TextStyle(fontWeight: FontWeight.bold)),
                  if (cal) const LinearProgressIndicator(),
                  if (!cal) ...[
                    Text('Her hızda süre · Toplam ≈ ${3 * seconds + 2} sn'),
                    Wrap(
                      spacing: 8,
                      children: [
                        for (final value in [30, 40, 60])
                          ChoiceChip(
                            label: Text('$value sn'),
                            selected: seconds == value,
                            showCheckmark: false,
                            onSelected: (_) => setState(() => seconds = value),
                          ),
                      ],
                    ),
                  ],
                  if (!cal)
                    OutlinedButton.icon(
                      onPressed: canCmd ? calibrate : null,
                      icon: const Icon(Icons.model_training),
                      label: Text(m.calibrated ? 'Yeniden kalibre et' : 'Kalibre et'),
                    ),
                ],
              ),
            ),
          ),
        const SectionTitle('Güvenlik'),
        const Card(
          child: Padding(
            padding: EdgeInsets.all(16),
            child: Text(
              '• ACİL DURDUR ve Durdur her zaman PIN\'siz çalışır.\n'
              '• Motor yalnız kontrolü açık bir uygulama bağlıyken döner: bu uygulama kapanır, arka plana alınır '
              'veya bağlantı koparsa motor en geç 15 s içinde kendiliğinden durur.\n'
              '• Sensör (I2C) arızası, kart hatası veya sunucu kapanmasında motor durdurulur.',
              style: TextStyle(fontSize: 13, height: 1.5),
            ),
          ),
        ),
      ],
    );
  }
}

class _PinCard extends StatefulWidget {
  final MotorScope ms;
  const _PinCard({required this.ms});
  @override
  State<_PinCard> createState() => _PinCardState();
}

class _PinCardState extends State<_PinCard> {
  final ctrl = TextEditingController();
  String? err;
  bool busy = false;

  Future<void> submit() async {
    setState(() => busy = true);
    final e = await widget.ms.login(ctrl.text.trim());
    if (!mounted) return;
    setState(() {
      busy = false;
      err = e;
    });
    if (e == null) {
      ctrl.clear();
      HapticFeedback.lightImpact();
    }
  }

  @override
  void dispose() {
    ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Card(
    color: Pal.panel2,
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Row(
            children: [
              Icon(Icons.lock, color: Pal.warn),
              SizedBox(width: 8),
              Text('Kontrol kilitli', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
            ],
          ),
          const SizedBox(height: 4),
          const Text(
            'Başlatmak, hız değiştirmek ve kalibre etmek için PIN girin. İzleme PIN\'siz açıktır.',
            style: TextStyle(color: Pal.dim, fontSize: 12.5),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: ctrl,
                  obscureText: true,
                  keyboardType: TextInputType.number,
                  inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(8)],
                  decoration: InputDecoration(
                    labelText: 'PIN',
                    errorText: err,
                    border: const OutlineInputBorder(),
                    isDense: true,
                  ),
                  onSubmitted: (_) => submit(),
                ),
              ),
              const SizedBox(width: 12),
              FilledButton(onPressed: busy ? null : submit, child: const Text('Kilidi aç')),
            ],
          ),
        ],
      ),
    ),
  );
}

class _UnlockedBar extends StatelessWidget {
  final MotorScope ms;
  const _UnlockedBar({required this.ms});
  @override
  Widget build(BuildContext context) => Card(
    color: Color.lerp(Pal.panel, Pal.ok, 0.10),
    child: ListTile(
      leading: const Icon(Icons.lock_open, color: Pal.ok),
      title: const Text('Kontrol açık'),
      subtitle: const Text('Bu uygulama açık kaldıkça motor çalışabilir'),
      trailing: TextButton(onPressed: ms.lock, child: const Text('Kilitle')),
    ),
  );
}
