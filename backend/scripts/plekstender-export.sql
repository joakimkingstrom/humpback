-- What one person has in a Plekstender instance, as one JSON document for Humpback to
-- take in (`humpback import-plekstender`): their ratings and play counts, their listening
-- history, the gigs they went to, and the upcoming gigs with their stars and tickets.
--
-- Run it against Plekstender's database, with the person's name there:
--
--   docker compose exec -T db psql -U plekstender -d plekstender -At -v user=NAME \
--     < plekstender-export.sql > plekstender-export.json
--
-- Nothing is changed. The library's tracks go along (file, names, album and artist), only
-- so that Humpback can tell which of its own tracks, albums and artists the ratings and
-- plays belong to: they aren't made into anything there.
\set ON_ERROR_STOP on
WITH me AS (
  SELECT id FROM users WHERE username = :'user'
), libraries AS (
  SELECT DISTINCT s.server_id FROM user_item_state s JOIN me ON s.user_id = me.id
   WHERE s.user_rating IS NOT NULL OR s.view_count > 0 OR s.skip_count > 0
)
SELECT json_build_object(
  'format', 'plekstender-export',
  'version', 1,
  'user', :'user',
  'found', (SELECT count(*) FROM me),
  'exported_at', now(),
  'tracks', (
    SELECT coalesce(json_agg(json_build_array(
             t.server_id, t.rating_key, t.file_path, t.artist_key, t.title_norm, a.title,
             t.album_rating_key, t.artist_rating_key)), '[]'::json)
      FROM tracks t
      LEFT JOIN albums a ON a.server_id = t.server_id AND a.rating_key = t.album_rating_key
     WHERE t.server_id IN (SELECT server_id FROM libraries)
  ),
  'states', (
    SELECT coalesce(json_agg(json_build_array(
             s.server_id, s.rating_key, s.item_type, s.user_rating, s.last_rated_at,
             s.view_count, s.skip_count, s.last_viewed_at)), '[]'::json)
      FROM user_item_state s JOIN me ON s.user_id = me.id
     WHERE s.user_rating IS NOT NULL OR s.view_count > 0 OR s.skip_count > 0
  ),
  'listens', (
    SELECT coalesce(json_agg(json_build_object(
             'listened_at', l.listened_at, 'source', l.source,
             'artist_name', l.artist_name, 'album_name', l.album_name,
             'track_name', l.track_name, 'artist_key', l.artist_key,
             'album_key', l.album_key, 'track_key', l.track_key,
             'duration_ms', l.duration_ms, 'artist_mbid', l.artist_mbid,
             'release_mbid', l.release_mbid, 'recording_mbid', l.recording_mbid,
             'client', l.client, 'address', l.address, 'network', l.network,
             'location', l.location, 'country_code', l.country_code,
             'continent_code', l.continent_code) ORDER BY l.listened_at), '[]'::json)
      FROM listens l JOIN me ON l.user_id = me.id
  ),
  'gigs', (
    SELECT coalesce(json_agg(json_build_object(
             'date', g.date, 'name', g.name, 'venue', g.venue, 'city', g.city,
             'country', g.country, 'latitude', g.latitude, 'longitude', g.longitude,
             'place_precision', g.place_precision, 'notes', g.notes,
             'artists', g.artists, 'setlists', g.setlists, 'source', g.source,
             'source_ref', g.source_ref, 'url', g.url, 'created_at', g.created_at)
             ORDER BY g.date, g.id), '[]'::json)
      FROM gigs g JOIN me ON g.user_id = me.id
  ),
  'live_shows', (
    SELECT coalesce(json_agg(json_build_object(
             'source', s.source, 'source_id', s.source_id, 'name', s.name,
             'festival', s.festival, 'start_date', s.start_date,
             'start_time', s.start_time, 'end_date', s.end_date, 'status', s.status,
             'venue', s.venue, 'city', s.city, 'region', s.region, 'country', s.country,
             'latitude', s.latitude, 'longitude', s.longitude,
             'distance_km', s.distance_km, 'ticket_url', s.ticket_url,
             'seller', s.seller, 'page_url', s.page_url, 'price_min', s.price_min,
             'price_max', s.price_max, 'currency', s.currency,
             'performers', s.performers, 'artists', s.artists,
             'fetched_at', s.fetched_at, 'starred_at', s.starred_at,
             'ticket_at', s.ticket_at) ORDER BY s.start_date, s.id), '[]'::json)
      FROM live_shows s JOIN me ON s.user_id = me.id
  )
);
