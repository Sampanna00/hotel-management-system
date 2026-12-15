# ABC Hotel Management System

A full-stack Hotel Management and Restaurant Ordering
Website built using Python and Django.

## Technology Stack

- Python
- Django 5.2 LTS
- Supabase PostgreSQL
- HTML5
- CSS3
- JavaScript
- Bootstrap 5
- Django Templates

## Applications

- Core: Public hotel website
- Accounts: User authentication and roles
- Restaurant: Menu, tables and ordering
- Hotel: Room management
- Reservations: Room booking system
- Dashboard: Staff and administration dashboard

## Project Status

Currently under development.

## Setup

1. Clone the repository.
2. Create a Python virtual environment.
3. Install dependencies:

   pip install -r requirements.txt

4. Create a .env file using .env.example.
5. Configure your Supabase database credentials.
6. Run the development server:

   python manage.py runserver

## Photo storage

Room and dish photos are stored in Supabase Storage, so everyone sees the same
photos. Without the `SUPABASE_*` values in `.env`, uploads are saved in the
local `media/` folder instead, and only you will see them.

One-time setup in the Supabase dashboard:

1. Storage > New bucket: name it `media` and tick **Public bucket**.
2. Storage > S3 Configuration > Access keys > New access key.
3. Put the project ref (from `https://<ref>.supabase.co`) and the two keys in
   `.env` (see `.env.example`).

Then copy any photos you have locally into the bucket:

   python manage.py upload_media

## Security

Never commit your .env file or database credentials.