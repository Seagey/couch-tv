package app.couchtv.launcher

import android.content.Context
import android.media.MediaMetadata
import android.media.session.MediaSession
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.os.Looper
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowMediaController

/** Where the song is (the time and the bar of Now playing), and the Spotify card finding its player after a TV restart. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class SongPlaceTest {
    private val playing = PlaybackState.STATE_PLAYING
    private val paused = PlaybackState.STATE_PAUSED

    @Test fun aPlayingSongMovesOnFromThePlayersLastReport() {
        assertEquals(8_211L + 5_000L, SpotifyPlayer.place(playing, 8_211, 100_000, 1f, 180_000, 105_000))
        assertEquals(8_211L + 10_000L, SpotifyPlayer.place(playing, 8_211, 100_000, 2f, 180_000, 105_000))
    }

    @Test fun aPausedSongStaysWhereItIs() {
        assertEquals(8_211L, SpotifyPlayer.place(paused, 8_211, 100_000, 1f, 180_000, 105_000))
    }

    @Test fun neverPastTheEndNorBeforeTheStart() {
        assertEquals(180_000L, SpotifyPlayer.place(playing, 170_000, 100_000, 1f, 180_000, 200_000))
        assertEquals(20_000L, SpotifyPlayer.place(playing, 10_000, 100_000, 1f, 0, 110_000))   // no length known
        assertEquals(0L, SpotifyPlayer.place(paused, -1, 100_000, 0f, 180_000, 105_000))
        assertEquals(8_211L, SpotifyPlayer.place(playing, 8_211, 0, 1f, 180_000, 105_000))      // no time given with the report
    }

    /** At a restart the player's session is there first and its song later, with no change in the list of sessions. */
    @Test fun aSongThatComesAfterTheSessionIsFound() {
        val context: Context = RuntimeEnvironment.getApplication()
        val session = MediaSession(context, "player")
        val controller = android.media.session.MediaController(context, session.sessionToken)
        val shadow = Shadow.extract<ShadowMediaController>(controller)
        shadow.setPackageName("com.spotify.tv.android")
        shadow.setPlaybackState(PlaybackState.Builder().setState(paused, 152_894, 0f).build())
        shadowOf(context.getSystemService(MediaSessionManager::class.java)).addController(controller)

        val listener = Robolectric.buildService(SpotifyMediaListener::class.java).create().get()
        listener.onListenerConnected()
        shadowOf(Looper.getMainLooper()).idle()
        assertFalse(listener.currentStateJson().getBoolean("available"))

        shadow.setMetadata(MediaMetadata.Builder().putString(MediaMetadata.METADATA_KEY_TITLE, "A song").build())
        shadowOf(Looper.getMainLooper()).idle()
        listener.lookAgain()
        shadowOf(Looper.getMainLooper()).idle()
        val now = listener.currentStateJson()
        assertTrue(now.getBoolean("available"))
        assertEquals("A song", now.getString("title"))
        assertEquals(152_894L, now.getLong("position"))
    }
}
