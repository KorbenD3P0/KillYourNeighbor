package com.dienamicengine.killyourneighbor

import org.junit.Assert.*
import org.junit.Test

class SavedGamesTest {
    private class MapStore(val m: MutableMap<String, String> = mutableMapOf()) : KeyValue {
        override fun get(key: String) = m[key]
        override fun put(key: String, value: String?) { if (value == null) m.remove(key) else m[key] = value }
    }

    private var clock = 100L
    private fun games(s: MapStore = MapStore()) = SavedGames(s) { clock++ }

    @Test fun startsEmpty() = assertTrue(games().all().isEmpty())

    @Test fun savesSeveralGamesMostRecentFirst() {
        val g = games()
        g.save("AAAA", "t1", "Ann"); g.save("BBBB", "t2", "Ann"); g.save("CCCC", "t3", "Ann")
        assertEquals(listOf("CCCC", "BBBB", "AAAA"), g.all().map { it.code })
    }

    @Test fun savingAgainReplacesTheTokenAndMovesItUp() {
        val g = games()
        g.save("AAAA", "old", "Ann"); g.save("BBBB", "t2", "Ann"); g.save("AAAA", "new", "Ann")
        assertEquals(listOf("AAAA", "BBBB"), g.all().map { it.code })
        assertEquals("new", g.find("AAAA")?.token)
    }

    @Test fun touchMovesAGameToTheTop() {
        val g = games()
        g.save("AAAA", "t1", "Ann"); g.save("BBBB", "t2", "Ann")
        g.touch("AAAA")
        assertEquals("AAAA", g.all().first().code)
        g.touch("NOPE")                                  // unknown: nothing happens
        assertEquals(2, g.all().size)
    }

    @Test fun removeForgetsOnlyThatGame() {
        val g = games()
        g.save("AAAA", "t1", "Ann"); g.save("BBBB", "t2", "Ann")
        g.remove("AAAA")
        assertEquals(listOf("BBBB"), g.all().map { it.code })
    }

    @Test fun keepsAtMostTwentyDroppingTheOldest() {
        val g = games()
        for (i in 1..25) g.save("G%03d".format(i), "t$i", "Ann")
        val all = g.all()
        assertEquals(20, all.size)
        assertEquals("G025", all.first().code)
        assertNull(g.find("G001"))
    }

    @Test fun survivesAcrossInstances() {
        val s = MapStore()
        games(s).save("AAAA", "t1", "Ann")
        assertEquals("t1", games(s).find("AAAA")?.token)
    }

    @Test fun adoptsTheOldSingleSessionOnce() {
        val s = MapStore(mutableMapOf("code" to "OLDX", "token" to "tok", "name" to "Ann"))
        val g = games(s)
        assertEquals(listOf("OLDX"), g.all().map { it.code })
        assertEquals("Ann", g.all().first().name)
        assertNull(s.get("code")); assertNull(s.get("token"))
        g.remove("OLDX")
        assertTrue(g.all().isEmpty())                    // it does not come back
    }

    @Test fun damagedDataIsIgnoredNotFatal() {
        val s = MapStore(mutableMapOf("games" to "{not json"))
        assertTrue(games(s).all().isEmpty())
        games(s).save("AAAA", "t", "Ann")                // and it can be written over
        assertEquals(1, games(s).all().size)
    }
}
