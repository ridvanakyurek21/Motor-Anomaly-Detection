import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../theme.dart';

class SettingsScreen extends StatefulWidget {
  final MotorScope ms;
  const SettingsScreen({super.key, required this.ms});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final ctrl = TextEditingController(text: widget.ms.server);
  String? result;
  bool ok = false, busy = false;

  Future<void> test({bool save = false}) async {
    setState(() => busy = true);
    final e = await widget.ms.testServer(ctrl.text);
    if (!mounted) return;
    setState(() {
      busy = false;
      ok = e == null;
      result = e ?? 'Bağlantı tamam';
    });
    if (e == null && save) {
      await widget.ms.setServer(ctrl.text);
      if (mounted) setState(() => result = 'Kaydedildi: ${widget.ms.server}');
    }
  }

  @override
  void dispose() {
    ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final ms = widget.ms;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 100),
      children: [
        const Text('Sunucu', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
        const SizedBox(height: 6),
        const Text(
          'Motorun bağlı olduğu bilgisayardaki MotorScope sunucusunun adresi. İnternetten: tools/app_start.sh '
          'komutunun yazdığı https://….trycloudflare.com adresi. Aynı ağdan: http://<bilgisayar-IP>:8800',
          style: TextStyle(color: Pal.dim, fontSize: 12.5),
        ),
        const SizedBox(height: 14),
        TextField(
          controller: ctrl,
          keyboardType: TextInputType.url,
          autocorrect: false,
          decoration: const InputDecoration(
            labelText: 'Sunucu adresi',
            hintText: 'https://ornek.trycloudflare.com',
            border: OutlineInputBorder(),
          ),
          onSubmitted: (_) => test(save: true),
        ),
        const SizedBox(height: 10),
        Row(
          children: [
            OutlinedButton(onPressed: busy ? null : () => test(), child: const Text('Bağlantıyı dene')),
            const SizedBox(width: 10),
            FilledButton(onPressed: busy ? null : () => test(save: true), child: const Text('Kaydet ve bağlan')),
          ],
        ),
        if (result != null)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Text(result!, style: TextStyle(color: ok ? Pal.ok : Pal.bad)),
          ),
        const SizedBox(height: 24),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Şu anki sunucu: ${ms.server.isEmpty ? '—' : ms.server}'),
                const SizedBox(height: 4),
                Text(
                  ms.connected ? 'Bağlı' : 'Bağlı değil${ms.error != null ? ': ${ms.error}' : ''}',
                  style: TextStyle(color: ms.connected ? Pal.ok : Pal.bad, fontSize: 12.5),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 24),
        const Text(
          'MotorScope · STM32F407 + ADXL345 / INA226 / NTC / BME280 · hibrit izleme v3.1 (AI + fizik '
          'kuralları). Üyelik yok, geçmiş kaydı tutulmaz.',
          style: TextStyle(color: Pal.dim, fontSize: 12),
        ),
      ],
    );
  }
}
