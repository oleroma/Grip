# Code style

Short rules for code in every repo, each with a bad and a good example. The examples are Kotlin;
the same holds in Rust and C#.

## Name numbers
Bad: `if (dx > 48) open()`
Good: `const val OPEN_DISTANCE_DP = 48`, then `if (dx > OPEN_DISTANCE_DP) open()`

## One `when` or `match` instead of nested if/else
Bad:
```kotlin
if (a) { if (b) x() else y() } else { if (b) z() else w() }
```
Good:
```kotlin
when {
    a && b -> x()
    a -> y()
    b -> z()
    else -> w()
}
```

## Return early
Bad: `fun f(x: Item?) { if (x != null) { if (x.ready) { use(x) } } }`
Good: `fun f(x: Item?) { if (x == null || !x.ready) return; use(x) }`

## filter and map over hand-built loops
Bad: `val out = mutableListOf<String>(); for (i in items) if (i.on) out.add(i.name)`
Good: `val out = items.filter { it.on }.map { it.name }`

## Plain checks
Bad: `if (list.size == 0)`, `if (flag == true)`
Good: `if (list.isEmpty())`, `if (flag)`

## No unused parameters
Bad: a parameter passed down three calls and never read.
Good: remove it, and add it back when code reads it.

## Change the data, not add a flag
When a feature doesn't fit the existing data, change the data structure instead of adding a flag or
special case.
Bad: `var fromSearch = false`, set before `open(item)` and checked deep inside it.
Good: `open(item, Source.SEARCH)`, where the source is part of the call's data.

## Split only where it makes sense
Split a function only where the pieces make sense alone. If the pieces pass the same values to each
other, put those values in a struct or keep the function whole.
Bad: `drawIcon(x, y, w, h, scale, alpha)` and `drawLabel(x, y, w, h, scale, alpha)` split out of one function.
Good: `class Box(val x: Float, val y: Float, val w: Float, val h: Float, val scale: Float, val alpha: Float)`,
then `drawIcon(box)` and `drawLabel(box)`; or keep the function whole.

## Enums over strings and flags
When a value is one of a few known choices, make it an enum and `when`/`match` it without `else`.
Bad: `lock: String = "left"`, `draw(l, false, true)`
Good: `enum class Lock { PORTRAIT, LEFT, RIGHT }`, `draw(l, Label.HIDDEN)`
