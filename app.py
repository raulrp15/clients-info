import os
import csv
import io

from flask import Flask, render_template, request, jsonify, Response
from dotenv import load_dotenv

from scraper import search_businesses

load_dotenv()

app = Flask(__name__)
API_KEY = os.getenv("GOOGLE_PLACES_API_KEY", "")


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/search", methods=["POST"])
def search():
    data = request.get_json()
    business_type = data.get("business_type", "").strip()
    location = data.get("location", "Sevilla").strip()

    if not business_type:
        return jsonify({"error": "Introduce un tipo de negocio."}), 400

    result = search_businesses(business_type, location, api_key=API_KEY or None)
    return jsonify(result)


@app.route("/export", methods=["POST"])
def export():
    data = request.get_json()
    results = data.get("resultados", [])

    si = io.StringIO()
    writer = csv.writer(si)
    writer.writerow(["Nombre", "Dirección", "Teléfono", "Email", "Web", "Tiene Web", "Fuente"])
    for b in results:
        writer.writerow([
            b.get("name", ""),
            b.get("address", ""),
            b.get("phone", ""),
            b.get("email", ""),
            b.get("website", ""),
            "Sí" if b.get("has_website") else "No",
            b.get("source", ""),
        ])

    output = si.getvalue()
    return Response(
        output,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=resultados.csv"},
    )


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
