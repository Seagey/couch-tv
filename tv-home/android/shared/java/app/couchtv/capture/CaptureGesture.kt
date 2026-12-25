package app.couchtv.capture

data class CaptureKey(val code: Int, val scan: Int)
data class CapturePress(val key: CaptureKey, val down: Boolean, val at: Long, val repeat: Int = 0, val cancelled: Boolean = false)
data class CaptureGesture(val kind: String, val keys: List<CaptureKey>) {
    fun valid(): Boolean = kind in setOf("single", "double", "long", "sequence", "chord") &&
        keys.size in (if (kind == "sequence" || kind == "chord") 2..4 else 1..1) &&
        keys.all { it.code > 0 && it.code !in ESCAPE && it.scan >= 0 } &&
        (kind != "chord" || keys.distinct().size == keys.size)
    companion object {
        // Home, Back, power, TV power, sleep, wake and soft sleep remain escape routes.
        val ESCAPE = setOf(3, 4, 26, 111, 177, 179, 181, 223, 224, 276)
    }
}

/** Buffers only the chosen gesture. Every failed prefix is returned to the adapter for balanced replay. */
class CaptureRecognizer(val gesture: CaptureGesture) {
    data class Result(val consume: Boolean = false, val fire: Boolean = false, val replay: List<CapturePress> = emptyList())
    private val held = linkedSetOf<CaptureKey>()
    private val swallowed = mutableSetOf<CaptureKey>()
    private val events = mutableListOf<CapturePress>()
    private var taps = 0
    private var start = 0L
    private var deadline = Long.MAX_VALUE
    init { require(gesture.valid()) }

    fun flush(): Result {
        val replay = events.toList()
        swallowed.addAll(held)
        clear()
        return Result(replay = replay)
    }

    private fun clear() { events.clear(); held.clear(); taps = 0; deadline = Long.MAX_VALUE; start = 0 }
    private fun fire(): Result {
        swallowed.addAll(held)
        clear()
        return Result(consume = true, fire = true)
    }

    fun tick(now: Long): Result {
        if (events.isEmpty() || now < deadline) return Result()
        return if (gesture.kind == "long" && held.isNotEmpty()) fire() else flush()
    }

    fun offer(e: CapturePress, active: Boolean): Result {
        if (e.key in swallowed) {
            if (!e.down) swallowed.remove(e.key)
            return Result(consume = true)
        }
        if (e.cancelled) {
            val ours = e.key in held
            val pending = mutableMapOf<CaptureKey, CapturePress>()
            val completed = mutableListOf<CapturePress>()
            events.forEach { p ->
                if (p.down) pending[p.key] = p
                else pending.remove(p.key)?.let { completed.add(it); completed.add(p) }
            }
            swallowed.addAll(held)
            clear()
            if (!e.down) swallowed.remove(e.key)
            return Result(consume = ours, replay = completed)
        }
        if (!active || e.key.code in CaptureGesture.ESCAPE) {
            val r = flush()
            return if (e.key in swallowed) { if (!e.down) swallowed.remove(e.key); r.copy(consume = true) } else r
        }
        val timed = tick(e.at)
        if (timed.fire) {
            if (e.key in swallowed) { if (!e.down) swallowed.remove(e.key); return timed }
            return timed.copy(consume = false)
        }
        val replay = timed.replay
        if (e.key in swallowed) {
            if (!e.down) swallowed.remove(e.key)
            return Result(consume = true, replay = replay)
        }
        if (e.key !in gesture.keys) return Result(replay = replay + flush().replay)
        if (e.repeat > 0) return Result(consume = e.key in held, replay = replay)
        if (e.down) {
            val expected = when (gesture.kind) {
                "sequence" -> held.isEmpty() && e.key == gesture.keys.getOrNull(taps)
                "chord" -> e.key !in held
                else -> held.isEmpty() && e.key == gesture.keys.first()
            }
            if (!expected) {
                val prefix = flush().replay
                swallowed.add(e.key)
                return Result(consume = true, replay = replay + prefix + e)
            }
            if (events.isEmpty()) start = e.at
            held.add(e.key); events.add(e)
            deadline = when (gesture.kind) { "long" -> start + LONG_MS; "chord" -> start + CHORD_MS; else -> e.at + GAP_MS }
            if (gesture.kind == "chord" && held.size == gesture.keys.size) return fire().copy(replay = replay)
            return Result(consume = true, replay = replay)
        }
        if (e.key !in held) return Result(replay = replay)
        held.remove(e.key); events.add(e)
        taps++
        return when {
            gesture.kind == "single" -> fire().copy(replay = replay)
            gesture.kind == "double" && taps == 2 -> fire().copy(replay = replay)
            gesture.kind == "sequence" && taps == gesture.keys.size -> fire().copy(replay = replay)
            gesture.kind == "long" || gesture.kind == "chord" -> Result(consume = true, replay = replay + flush().replay)
            else -> { deadline = e.at + GAP_MS; Result(consume = true, replay = replay) }
        }
    }

    companion object {
        const val GAP_MS = 450L
        const val LONG_MS = 650L
        const val CHORD_MS = 250L
    }
}

/** Learning records real down/up events, never assumes a remote can report simultaneous buttons. */
object CaptureLearning {
    fun observed(kind: String, events: List<CapturePress>): CaptureGesture? {
        if (events.isEmpty() || events.size > 32 || events.any { it.cancelled || it.key.code in CaptureGesture.ESCAPE }) return null
        val downs = events.filter { it.down && it.repeat == 0 }
        val ups = events.filter { !it.down }
        val held = mutableSetOf<CaptureKey>()
        for (e in events) {
            if (e.repeat > 0) continue
            if (e.down) { if (!held.add(e.key)) return null }
            else if (!held.remove(e.key)) return null
        }
        if (held.isNotEmpty()) return null
        if (downs.size != ups.size || downs.any { d -> ups.none { it.key == d.key && it.at >= d.at } }) return null
        val keys = when (kind) {
            "single" -> if (downs.size == 1) downs.map { it.key } else return null
            "double" -> if (downs.size == 2 && downs[0].key == downs[1].key && downs[1].at - ups[0].at in 0..CaptureRecognizer.GAP_MS) listOf(downs[0].key) else return null
            "long" -> if (downs.size == 1 && ups[0].at - downs[0].at >= CaptureRecognizer.LONG_MS) listOf(downs[0].key) else return null
            "sequence" -> if (downs.size in 2..4 && downs.indices.drop(1).all { n -> downs[n].at - ups[n - 1].at in 0..CaptureRecognizer.GAP_MS }) downs.map { it.key } else return null
            "chord" -> {
                if (downs.size !in 2..4 || downs.last().at - downs.first().at > CaptureRecognizer.CHORD_MS || ups.first().at < downs.last().at) return null
                downs.map { it.key }.distinct().takeIf { it.size == downs.size } ?: return null
            }
            else -> return null
        }
        return CaptureGesture(kind, keys).takeIf { it.valid() }
    }
}
