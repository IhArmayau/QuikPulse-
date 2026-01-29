# ~/quikflo/run.py
from app.app import create_app

app = create_app()

if __name__ == "__main__":
    # host="0.0.0.0" allows access from other devices on your Wi-Fi
    # port 5000 is the default Flask port
    app.run(debug=True, host="0.0.0.0", port=5000)
