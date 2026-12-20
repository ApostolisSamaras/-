# Software-Engineering Tennis Court Reservation App

A  tennis court reservation cli app
using Python and SQLite .

## Installation

```sh
python main.py
```


## Docker

Start the same app with the SQLite database:
```sh
docker build -t tennis-reservations .
docker run --rm -it -v tennis-reservations-data:/data tennis-reservations
```
