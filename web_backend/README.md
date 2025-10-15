# Project Setup

## Create and activate a virtual environment
```
python3 -m venv venv
source venv/bin/activate # On Windows, use `venv\Scripts\activate`
```

## Install all required packages
```
pip install django django-allauth djangorestframework dj-rest-auth djangorestframework-simplejwt django_extensions requests cryptography pyopenssl Werkzeug
```

## If running for hte first time, or after deleting the sqlite db file, run this to recreate the superuser account
```
python manage.py createsuperuser
```

## If running for the first time, or after changing settings.py/urls.py/etc, run migrations
```
python manage.py migrate
```

## Run the webapp
```
python manage.py runserver
```

## Alternatively run with https enabled using local self-signed certificate (you need to create these pem files)
```
python manage.py runserver_plus --cert-file app.iotsmarthome.org.pem --key-file app.iotsmarthome.org-key.pem 0.0.0.0:8000
```
