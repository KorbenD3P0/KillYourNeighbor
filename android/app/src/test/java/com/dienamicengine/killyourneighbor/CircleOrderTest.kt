package com.dienamicengine.killyourneighbor

import com.dienamicengine.killyourneighbor.ui.circleOrder
import org.junit.Assert.assertEquals
import org.junit.Test

class CircleOrderTest {
    @Test fun twoColumnsReadAsALoop() {
        assertEquals(listOf(0, 1), circleOrder(2))
        assertEquals(listOf(0, 1, 2), circleOrder(3))
        assertEquals(listOf(0, 1, 3, 2), circleOrder(4))          // 1 2 / 4 3
        assertEquals(listOf(0, 1, 4, 2, 3), circleOrder(5))
        assertEquals(listOf(0, 1, 5, 2, 4, 3), circleOrder(6))    // 1 2 / 6 3 / 5 4
    }
}
