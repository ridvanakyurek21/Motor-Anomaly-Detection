// MotorScope — live motor monitoring and remote control (web + Android).
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'screens/alarms.dart';
import 'screens/charts.dart';
import 'screens/control.dart';
import 'screens/overview.dart';
import 'screens/settings.dart';
import 'theme.dart';
import 'widgets.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(MotorScopeApp(ms: MotorScope()..init()));
}

class MotorScopeApp extends StatelessWidget {
  final MotorScope ms;
  const MotorScopeApp({super.key, required this.ms});

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'MotorScope',
    debugShowCheckedModeBanner: false,
    theme: buildTheme(),
    home: Shell(ms: ms),
  );
}

class Shell extends StatefulWidget {
  final MotorScope ms;
  const Shell({super.key, required this.ms});

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> with WidgetsBindingObserver {
  int tab = 0;
  StreamSubscription<Alarm>? sub;
  bool settingsForced = false;

  MotorScope get ms => widget.ms;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    ms.addListener(_changed);
    sub = ms.newAlarms.listen((a) {
      HapticFeedback.vibrate();
      SystemSound.play(SystemSoundType.alert);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          backgroundColor: Pal.bad,
          duration: const Duration(seconds: 6),
          content: Text(
            'ANOMALİ: ${a.names.join(' · ')}${a.reason != null ? '\n${a.reason}' : ''}',
            style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700),
          ),
          action: SnackBarAction(label: 'GÖR', textColor: Colors.white, onPressed: () => setState(() => tab = 2)),
        ),
      );
    });
    // Android without a saved server: open the settings first.
    Future.delayed(const Duration(milliseconds: 300), () {
      if (mounted && ms.server.isEmpty && !settingsForced) {
        settingsForced = true;
        setState(() => tab = 4);
      }
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Background: stop polling (the server then stops a running motor = dead man).  Foreground: resume.
    if (state == AppLifecycleState.paused) ms.stopPolling();
    if (state == AppLifecycleState.resumed && ms.server.isNotEmpty) ms.start();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    ms.removeListener(_changed);
    sub?.cancel();
    super.dispose();
  }

  static const dests = [
    (Icons.dashboard_outlined, Icons.dashboard, 'Durum'),
    (Icons.show_chart, Icons.show_chart, 'Grafikler'),
    (Icons.notifications_outlined, Icons.notifications, 'Alarmlar'),
    (Icons.tune_outlined, Icons.tune, 'Kontrol'),
    (Icons.settings_outlined, Icons.settings, 'Ayarlar'),
  ];

  Widget _page() => switch (tab) {
    0 => OverviewScreen(ms: ms, goTo: (t) => setState(() => tab = t)),
    1 => ChartsScreen(ms: ms),
    2 => AlarmsScreen(ms: ms),
    3 => ControlScreen(ms: ms),
    _ => SettingsScreen(ms: ms),
  };

  @override
  Widget build(BuildContext context) {
    final wide = MediaQuery.sizeOf(context).width >= 800;
    final activeAlarms = ms.alarms.where((a) => a.active).length;
    Widget badge(Widget icon, int i) =>
        i == 2 && activeAlarms > 0 ? Badge(label: Text('$activeAlarms'), child: icon) : icon;
    final body = Column(
      children: [
        _TopBar(ms: ms, compact: !wide),
        Expanded(child: _page()),
      ],
    );
    return Scaffold(
      body: SafeArea(
        child: wide
            ? Row(
                children: [
                  NavigationRail(
                    selectedIndex: tab,
                    onDestinationSelected: (i) => setState(() => tab = i),
                    labelType: NavigationRailLabelType.all,
                    leading: const Padding(
                      padding: EdgeInsets.symmetric(vertical: 14),
                      child: Icon(Icons.settings_input_component, color: Pal.accent, size: 30),
                    ),
                    destinations: [
                      for (final (i, d) in dests.indexed)
                        NavigationRailDestination(
                          icon: badge(Icon(d.$1), i),
                          selectedIcon: badge(Icon(d.$2), i),
                          label: Text(d.$3),
                        ),
                    ],
                  ),
                  const VerticalDivider(width: 1),
                  Expanded(child: body),
                ],
              )
            : body,
      ),
      bottomNavigationBar: wide
          ? null
          : NavigationBar(
              selectedIndex: tab,
              onDestinationSelected: (i) => setState(() => tab = i),
              labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
              height: 64,
              destinations: [
                for (final (i, d) in dests.indexed)
                  NavigationDestination(icon: badge(Icon(d.$1), i), selectedIcon: badge(Icon(d.$2), i), label: d.$3),
              ],
            ),
    );
  }
}

class _TopBar extends StatelessWidget {
  final MotorScope ms;
  final bool compact;
  const _TopBar({required this.ms, required this.compact});

  @override
  Widget build(BuildContext context) {
    final p = ms.live;
    final status = ms.connected ? p.status : 'idle';
    final c = Pal.status(status);
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 10, 12, 10),
      decoration: const BoxDecoration(
        border: Border(bottom: BorderSide(color: Pal.line)),
      ),
      child: Row(
        children: [
          if (compact) ...[
            const Icon(Icons.settings_input_component, color: Pal.accent, size: 22),
            const SizedBox(width: 8),
          ],
          if (!compact) ...[
            const Text('MotorScope', style: TextStyle(fontWeight: FontWeight.w900, fontSize: 18)),
            const SizedBox(width: 12),
          ],
          Expanded(
            child: Align(
              alignment: Alignment.centerLeft,
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                decoration: BoxDecoration(
                  color: c.withValues(alpha: 0.18),
                  borderRadius: BorderRadius.circular(20),
                  border: Border.all(color: c.withValues(alpha: 0.6)),
                ),
                child: Text(
                  !ms.connected
                      ? (compact ? 'YOK' : 'BAĞLANTI YOK')
                      : compact
                      ? (status == 'idle' ? '%${p.motor.duty}' : p.statusTr)
                      : '${p.statusTr} · ${p.motor.stateTr} · %${p.motor.duty}',
                  overflow: TextOverflow.ellipsis,
                  style: mono.copyWith(color: c, fontWeight: FontWeight.w800, fontSize: 12.5),
                ),
              ),
            ),
          ),
          const SizedBox(width: 8),
          Tooltip(
            message: ms.connected ? 'sunucuya bağlı' : 'bağlantı yok',
            child: Icon(
              ms.connected ? Icons.cloud_done : Icons.cloud_off,
              color: ms.connected ? Pal.ok : Pal.bad,
              size: 20,
            ),
          ),
          const SizedBox(width: 10),
          EstopButton(ms: ms, compact: true),
        ],
      ),
    );
  }
}
