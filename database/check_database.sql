USE eventhub;

SHOW TABLES;

-- Your existing database should contain these six tables:
-- users, events, venues, seats, bookings, tickets

-- After creating your first account, you can promote it to organizer:
-- UPDATE users SET role='organizer' WHERE email='your-email@example.com';

-- To promote your own account to administrator:
-- UPDATE users SET role='admin' WHERE email='your-email@example.com';
