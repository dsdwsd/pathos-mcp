using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace PathosAgentBridge;

internal static class Refl
{
    private const BindingFlags AllFlags = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;

    public static object Get(object obj, string name)
    {
        if (obj == null) return null;
        var t = obj.GetType();
        while (t != null)
        {
            var prop = t.GetProperty(name, AllFlags);
            if (prop != null) return prop.GetValue(obj);
            var field = t.GetField(name, AllFlags);
            if (field != null) return field.GetValue(obj);
            t = t.BaseType;
        }
        return null;
    }

    public static T Get<T>(object obj, string name) => (T)Get(obj, name);

    public static void Set(object obj, string name, object value)
    {
        if (obj == null) return;
        var t = obj.GetType();
        while (t != null)
        {
            var prop = t.GetProperty(name, AllFlags);
            if (prop != null && prop.CanWrite)
            {
                prop.SetValue(obj, value);
                return;
            }
            var field = t.GetField(name, AllFlags);
            if (field != null)
            {
                field.SetValue(obj, value);
                return;
            }
            t = t.BaseType;
        }
    }

    public static object Call(object obj, string name, params object[] args)
    {
        if (obj == null) return null;
        var t = obj.GetType();
        var argTypes = args.Select(a => a?.GetType()).ToArray();
        while (t != null)
        {
            var candidates = t.GetMethods(AllFlags).Where(m => m.Name == name).ToList();
            MethodInfo exact = null;
            MethodInfo compat = null;
            foreach (var m in candidates)
            {
                var ps = m.GetParameters();
                if (ps.Length != args.Length) continue;
                bool allMatch = true;
                bool exactMatch = true;
                for (int i = 0; i < ps.Length; i++)
                {
                    if (args[i] == null)
                    {
                        if (ps[i].ParameterType.IsValueType && Nullable.GetUnderlyingType(ps[i].ParameterType) == null)
                        {
                            allMatch = false;
                            break;
                        }
                        exactMatch = false;
                    }
                    else
                    {
                        if (!ps[i].ParameterType.IsAssignableFrom(argTypes[i]))
                        {
                            allMatch = false;
                            break;
                        }
                        if (ps[i].ParameterType != argTypes[i])
                            exactMatch = false;
                    }
                }
                if (allMatch)
                {
                    if (exactMatch) { exact = m; break; }
                    compat ??= m;
                }
            }
            var target = exact ?? compat;
            if (target != null)
                return target.Invoke(obj, args);
            t = t.BaseType;
        }
        throw new MissingMethodException(obj.GetType().FullName, $"{name}({args.Length} args)");
    }

    public static object FindInstanceInObjectGraph(object root, Func<object, bool> predicate, int maxDepth = 4)
    {
        if (root == null) return null;
        var visited = new HashSet<object>(ReferenceEqualityComparer.Instance);
        var queue = new Queue<(object obj, int depth)>();
        queue.Enqueue((root, 0));
        visited.Add(root);

        while (queue.Count > 0)
        {
            var (cur, depth) = queue.Dequeue();
            if (cur == null) continue;
            if (predicate(cur)) return cur;
            if (depth >= maxDepth) continue;

            var type = cur.GetType();
            if (type.IsPrimitive || cur is string || type.IsEnum) continue;

            if (cur is Delegate del)
            {
                foreach (var d in del.GetInvocationList())
                {
                    if (d.Target != null && visited.Add(d.Target))
                        queue.Enqueue((d.Target, depth + 1));
                }
                continue;
            }

            if (cur is IEnumerable en)
            {
                int count = 0;
                foreach (var item in en)
                {
                    if (item != null && visited.Add(item))
                        queue.Enqueue((item, depth + 1));
                    if (++count > 100) break;
                }
            }

            for (var t = type; t != null && t != typeof(object); t = t.BaseType)
            {
                foreach (var f in t.GetFields(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
                {
                    if (f.FieldType.IsPrimitive || f.FieldType == typeof(string)) continue;
                    object val;
                    try { val = f.GetValue(cur); } catch { continue; }
                    if (val != null && visited.Add(val))
                        queue.Enqueue((val, depth + 1));
                }
            }
        }
        return null;
    }

    public static List<(Inv.WpfButton Button, string Text, Rect Bounds)> CollectVisibleWpfButtons()
    {
        var results = new List<(Inv.WpfButton, string, Rect)>();
        var app = System.Windows.Application.Current;
        if (app == null) return results;

        foreach (Window win in app.Windows)
        {
            if (!win.IsVisible) continue;
            WalkVisual(win, win, results);
        }
        return results;

        static void WalkVisual(DependencyObject node, Window rootWin, List<(Inv.WpfButton, string, Rect)> list)
        {
            if (node is UIElement ui && !ui.IsVisible) return;

            if (node is Inv.WpfButton btn && btn.IsEnabled && btn.IsHitTestVisible)
            {
                var texts = new List<string>();
                CollectTexts(btn, texts);
                var label = string.Join(" | ", texts.Where(s => !string.IsNullOrWhiteSpace(s)).Distinct());
                if (string.IsNullOrWhiteSpace(label))
                {
                    var autoName = System.Windows.Automation.AutomationProperties.GetName(btn);
                    if (!string.IsNullOrWhiteSpace(autoName))
                        label = autoName.Trim();
                    else if (btn.ToolTip is string tt && !string.IsNullOrWhiteSpace(tt))
                        label = tt.Trim();
                }
                Rect bounds = Rect.Empty;
                try
                {
                    var pt = btn.TransformToAncestor(rootWin).Transform(new System.Windows.Point(0, 0));
                    bounds = new Rect(pt.X, pt.Y, btn.ActualWidth, btn.ActualHeight);
                }
                catch { }
                if (btn.ActualWidth > 0 && btn.ActualHeight > 0)
                    list.Add((btn, label, bounds));
                // Do not return early in case nested clickable controls exist inside container buttons
            }

            int count = VisualTreeHelper.GetChildrenCount(node);
            for (int i = 0; i < count; i++)
            {
                WalkVisual(VisualTreeHelper.GetChild(node, i), rootWin, list);
            }
        }
    }

    public static List<string> CollectVisibleTexts()
    {
        var texts = new List<string>();
        var app = System.Windows.Application.Current;
        if (app == null) return texts;

        foreach (Window win in app.Windows)
        {
            if (!win.IsVisible) continue;
            CollectTexts(win, texts);
        }
        return texts.Where(s => !string.IsNullOrWhiteSpace(s)).Distinct().ToList();
    }

    private static void CollectTexts(DependencyObject node, List<string> texts)
    {
        if (node is UIElement ui && !ui.IsVisible) return;
        if (node is TextBlock tb && !string.IsNullOrWhiteSpace(tb.Text))
        {
            texts.Add(tb.Text.Trim());
        }
        int count = VisualTreeHelper.GetChildrenCount(node);
        for (int i = 0; i < count; i++)
        {
            CollectTexts(VisualTreeHelper.GetChild(node, i), texts);
        }
    }
}
