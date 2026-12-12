import 'package:material_ui/material_ui.dart';

/// Dark industrial palette; status colours are the only saturated colours on screen.
class Pal {
  static const bg = Color(0xFF0E1116);
  static const panel = Color(0xFF161B22);
  static const panel2 = Color(0xFF1C232C);
  static const line = Color(0xFF2A323D);
  static const text = Color(0xFFE6EDF3);
  static const dim = Color(0xFF8B96A3);
  static const accent = Color(0xFF4FA3FF);
  static const ok = Color(0xFF2FBF71);
  static const warn = Color(0xFFF2B33D);
  static const bad = Color(0xFFF0524F);
  static const idle = Color(0xFF6B7684);

  static Color status(String s) => switch (s) {
    'normal' => ok,
    'suspect' => warn,
    'anomaly' => bad,
    _ => idle,
  };

  // chart series
  static const current = Color(0xFF4FA3FF);
  static const voltage = Color(0xFFB48CFF);
  static const motorT = Color(0xFFFF8A5B);
  static const ambientT = Color(0xFF5BD1D7);
  static const vib = Color(0xFFE5D36A);
  static const ai = Color(0xFFF0524F);
  static const speed = Color(0xFF2FBF71);
}

ThemeData buildTheme() {
  final scheme = ColorScheme.fromSeed(
    seedColor: Pal.accent,
    brightness: Brightness.dark,
  ).copyWith(surface: Pal.panel, primary: Pal.accent, error: Pal.bad);
  return ThemeData(
    colorScheme: scheme,
    scaffoldBackgroundColor: Pal.bg,
    cardTheme: const CardThemeData(
      color: Pal.panel,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.all(Radius.circular(14)),
        side: BorderSide(color: Pal.line),
      ),
    ),
    appBarTheme: const AppBarTheme(backgroundColor: Pal.bg, elevation: 0, scrolledUnderElevation: 0),
    navigationBarTheme: const NavigationBarThemeData(backgroundColor: Pal.panel, indicatorColor: Pal.panel2),
    navigationRailTheme: const NavigationRailThemeData(backgroundColor: Pal.panel, indicatorColor: Pal.panel2),
    dividerColor: Pal.line,
    textTheme: Typography.whiteMountainView.apply(bodyColor: Pal.text, displayColor: Pal.text),
  );
}

const mono = TextStyle(fontFeatures: [FontFeature.tabularFigures()]);
