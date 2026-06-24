from flask import Flask, render_template, request, redirect, url_for, session , make_response
from pymongo import MongoClient
from openai import OpenAI
import pdfkit

path_wkhtmltopdf = r'C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe'
config = pdfkit.configuration(wkhtmltopdf=path_wkhtmltopdf)

app = Flask(__name__)
app.secret_key = 'cheie_secreta_2004'
client_ai = "cheie_secreta_open_AI"

client = MongoClient('mongodb://localhost:27017/')
db = client['SpalatorieAuto']
col_clienti = db['Client']
col_angajati = db['Angajati']
col_servicii = db['Servicii']

def get_toate_optiunile():
    servicii_db = list(col_servicii.find())
    optiuni = {}
    for doc in servicii_db:
        for p in doc.get('Produs', []):
            nume = p.get('nume_produs')
            pret = p.get('pret_produs', 0)
            if nume: optiuni[nume] = float(pret)
    if not optiuni:
        return [{"nume": "Spalat Exterior", "pret": 30.0}, {"nume": "Interior", "pret": 25.0}]
    return [{"nume": k, "pret": v} for k, v in optiuni.items()]

@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/admin/analiza_venituri_ai')
def analiza_venituri_ai():
    import json
    try:
        clienti = list(col_clienti.find({}, {"nume": 1, "Achizitie.suma": 1, "Achizitie.data_achizitiei": 1}))
        
        toate_tranzactiile = []
        for c in clienti:
            nume = c.get('nume', 'Anonim')
            achizitii = c.get('Achizitie', [])
            for a in achizitii:
                data_plata = a.get('data_achizitiei') 
                if data_plata and not isinstance(data_plata, str):
                    data_plata = data_plata.strftime("%Y-%m-%d")
                
                toate_tranzactiile.append({
                    "data": data_plata,
                    "suma": a.get('suma', 0),
                    "client": nume
                })

        prompt = (
            f"Analizează aceste tranzacții de la spălătoria auto: {toate_tranzactiile}. "
            "1. Generează date pentru un grafic zilnic (labels și data). "
            "2. Calculează totalul. "
            "3. Oferă 3 recomandări de business scurte (max 15 cuvinte fiecare) bazate pe fluxul de clienți și sume. "
            "Returnează EXCLUSIV acest format JSON: "
            "{'labels': [], 'data': [], 'total': 0, 'recomandari': ['rec1', 'rec2', 'rec3']}"
        )

        response = client_ai.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": "Ești un expert în strategii de marketing pentru spălătorii auto. Răspunzi DOAR JSON."},
                {"role": "user", "content": prompt}
            ],
            response_format={ "type": "json_object" } 
        )
        
        return response.choices[0].message.content

    except Exception as e:
        print(f"Eroare la procesare: {e}")
        return json.dumps({"error": str(e)}), 500

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user_id = request.form.get('user_id')
        parola = request.form.get('password').lower().strip()

        if user_id == '999' and parola == 'adminariana':
            session['is_admin'] = True
            session['client_id'] = '999'
            return redirect(url_for('panou_admin'))

        try:
            client_gasit = col_clienti.find_one({"_id": int(user_id)})
            
            if client_gasit:
                prenume_db = client_gasit.get('prenume', '').lower().strip()
                
                if parola == prenume_db:
                    session['client_id'] = user_id
                    session['is_admin'] = False
                    return redirect(url_for('profil_client'))
                else:
                    return render_template('login.html', error="Parolă incorectă!")
            else:
                return render_template('login.html', error="ID Client inexistent!")
        except ValueError:
            return render_template('login.html', error="ID-ul trebuie să fie un număr!")

    return render_template('login.html')

@app.route('/profile')
def profil_client():
    if 'client_id' not in session:
        return redirect(url_for('login'))
    
    c_id = int(session['client_id'])
    date_client = col_clienti.find_one({"_id": c_id})
    
    pipeline = [
        { '$match': { 'cod_client': c_id } },
        { '$lookup': {
            'from': 'Angajati',              
            'localField': 'cod_angajat',     
            'foreignField': '_id',          
            'as': 'info_angajat'            
        }},
        { '$project': {
            'Produs': 1,
            'timp': 1,
            'nume_real_angajat': { '$arrayElemAt': ['$info_angajat.nume_ang', 0] },
            'prenume_real_angajat': { '$arrayElemAt': ['$info_angajat.prenume_angajat', 0] }
        }}
    ]
    
    rezultat = list(col_servicii.aggregate(pipeline))
    servicii_date = rezultat[0] if rezultat else None
    
    return render_template('profile.html', 
                           client=date_client, 
                           servicii=servicii_date, 
                           is_admin=session.get('is_admin', False))
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/admin/report')
def panou_admin():
    if not session.get('is_admin'): return redirect(url_for('login'))
    
    pipeline = [
    { '$unwind': '$Achizitie' },
    { '$lookup': {
        'from': 'Servicii',
        'let': { 'id_c': '$_id' },
        'pipeline': [{ '$match': { '$expr': { '$eq': [{ '$toDouble': '$cod_client' }, { '$toDouble': '$$id_c' }] }}}],
        'as': 's_gasit'
    }},
    { '$project': {
        'ID_Client': '$_id',
        'Nume_C': { '$concat': ['$nume', ' ', '$prenume'] },
        'Marca': { '$arrayElemAt': ['$Vehicul.marca', 0] },
        'Model': { '$arrayElemAt': ['$Vehicul.model', 0] },
        'Nr_Inmatriculare': { '$arrayElemAt': ['$Vehicul.nr_inmatriculare', 0] },
        'ID_Achizitie': '$Achizitie.id',
        'Suma': '$Achizitie.suma',
        'Metoda_Plata': '$Achizitie.metoda_plata',
        'Utilizari': '$Achizitie.utilizari_ramase',
        'Data_P': '$Achizitie.data_achizitiei',
        
        'Cod_Angajat': { '$arrayElemAt': ['$s_gasit.cod_angajat', 0] },
        'Timp_Executie': { '$arrayElemAt': ['$s_gasit.timp', 0] },
        
        'Produse_Folosite': { '$arrayElemAt': ['$s_gasit.Produs.nume_produs', 0] }
    }}
]
    
    clienti_cu_review = list(col_clienti.find({"review": {"$gt": ""}}))
    
    angajati_db = list(col_angajati.find())

    return render_template('admin_report.html', 
                           all_achizitii=list(col_clienti.aggregate(pipeline)), 
                           all_angajati=angajati_db, 
                           angajati=angajati_db, 
                           optiuni=get_toate_optiunile(),
                           recenzii=clienti_cu_review)

@app.route('/admin/add_client', methods=['POST'])
def add_client():
    c_id = int(request.form.get('id') or 0)
    metoda_plata_aleasa = request.form.get('metoda_plata')
    timp_ales = request.form.get('timp') or "30 min"
   
    cod_angajat_ales = int(request.form.get('cod_angajat') or 0)
    data_aleasa = request.form.get('data_prestare')
    
    col_clienti.insert_one({
        "_id": c_id, 
        "nume": request.form.get('nume'), 
        "prenume": request.form.get('prenume'), 
        "telefon": request.form.get('telefon'),
        "Vehicul": [{
            "marca": request.form.get('marca'), 
            "model": request.form.get('model'), 
            "nr_inmatriculare": request.form.get('nr_inmat')
        }],
        "Achizitie": [{
            "id": 1, 
            "suma": float(request.form.get('suma') or 0), 
            "utilizari_ramase": int(request.form.get('utilizari') or 1),
            "metoda_plata": metoda_plata_aleasa,
            "data_achizitiei": data_aleasa,     
            "cod_angajat": cod_angajat_ales,
            "timp": timp_ales,  
        }]
    })
    
    nume_alese = request.form.getlist('produse_alese')
    if nume_alese:
        opt = get_toate_optiunile()
        p_list = [
            {
                "id_produs": i + 1, 
                "nume_produs": n, 
                "pret_produs": next((x['pret'] for x in opt if x['nume'] == n), 0.0)
            } for i, n in enumerate(nume_alese)
        ]
        col_servicii.insert_one({
            "cod_prod_servici": 1, 
            "cod_client": c_id, 
            "cod_angajat": cod_angajat_ales,   
            "data_serviciu": data_aleasa,     
            "Produs": p_list
        })
        
    return redirect(url_for('panou_admin'))
@app.route('/admin/edit_achizitie/<int:client_id>/<int:id_ach>', methods=['GET', 'POST'])
def edit_achizitie(client_id, id_ach):
    optiuni = get_toate_optiunile()
    angajati_lista = list(col_angajati.find())

    if request.method == 'POST':
        cod_angajat_nou = int(request.form.get('cod_angajat') or 0)
        data_noua = request.form.get('data_prestare')

    if request.method == 'POST':
        timp_nou = request.form.get('timp')

        col_clienti.update_one({"_id": client_id}, {"$set": {
            "nume": request.form.get('nume'), 
            "prenume": request.form.get('prenume'), 
            "telefon": request.form.get('telefon'),
            "Vehicul.0.marca": request.form.get('marca'), 
            "Vehicul.0.model": request.form.get('model'), 
            "Vehicul.0.nr_inmatriculare": request.form.get('nr_inmat')
        }})
 
        col_clienti.update_one({"_id": client_id, "Achizitie.id": id_ach}, {"$set": {
            "Achizitie.$.suma": float(request.form.get('suma') or 0),
            "Achizitie.$.utilizari_ramase": int(request.form.get('utilizari_ramase') or 0),
            "Achizitie.$.metoda_plata": request.form.get('metoda_plata'),
            "Achizitie.$.cod_angajat": cod_angajat_nou, 

            "Achizitie.$.data_achizitiei": data_noua     
        }})
        
        nume_alese = request.form.getlist('produse_alese')
        p_list = [{"id_produs": i+1, "nume_produs": n, "pret_produs": next((x['pret'] for x in optiuni if x['nume'] == n), 0.0)} for i, n in enumerate(nume_alese)]

        col_servicii.update_one({"cod_client": client_id, "cod_prod_servici": id_ach}, {"$set": {
            "Produs": p_list, 
            "cod_angajat": cod_angajat_nou,  
            "data_serviciu": data_noua, 
            "timp": timp_nou      
        }}, upsert=True)
        
        return redirect(url_for('panou_admin'))
    
   
    cl = col_clienti.find_one({"_id": client_id})
 
    serv_doc = col_servicii.find_one({"cod_client": client_id, "cod_prod_servici": id_ach})
    
    ach = next((a for a in cl.get('Achizitie', []) if a.get('id') == id_ach), None)

    if ach and not ach.get('cod_angajat'):
        if serv_doc:
            ach['cod_angajat'] = serv_doc.get('cod_angajat')

    data_formatata = ""
    if ach and ach.get('data_achizitiei'):
        d = ach['data_achizitiei']
        if hasattr(d, 'strftime'):
            data_formatata = d.strftime('%Y-%m-%d')
        else:
            data_formatata = str(d)[:10]

    veh = cl.get('Vehicul', [{}])[0]
    bifate = [p['nume_produs'] for p in serv_doc.get('Produs', [])] if serv_doc else []

    return render_template('edit_client.html', 
                           client=cl, 
                           ach=ach, 
                           data_precompletata=data_formatata, 
                           vehicul=veh, 
                           optiuni=optiuni, 
                           bifate=bifate, 
                           angajati=angajati_lista)
@app.route('/admin/sterge_achizitie/<int:client_id>/<int:id_ach>')
def sterge_achizitie(client_id, id_ach):
    col_clienti.update_one({"_id": client_id}, {"$pull": {"Achizitie": {"id": id_ach}}})
    col_servicii.delete_one({"cod_prod_servici": id_ach, "cod_client": client_id})
    return redirect(url_for('panou_admin'))

@app.route('/admin/add_angajat', methods=['POST'])
def add_angajat():
    col_angajati.insert_one({
        "_id": int(request.form.get('id')), 
        "nume_ang": request.form.get('n'), 
        "prenume_angajat": request.form.get('p'), 
        "telefon_angajat": request.form.get('t')
    })
    return redirect(url_for('panou_admin'))

@app.route('/admin/edit_angajat/<int:id>', methods=['GET', 'POST'])
def edit_angajat(id):
    ang = col_angajati.find_one({"_id": id})
    if request.method == 'POST':
        col_angajati.update_one({"_id": id}, {"$set": {
            "nume_ang": request.form.get('n'),
            "prenume_angajat": request.form.get('p'),
            "telefon_angajat": request.form.get('t')
        }})
        return redirect(url_for('panou_admin'))
    return render_template('edit_angajat.html', angajat=ang)

@app.route('/admin/sterge_angajat/<int:id>')
def sterge_angajat(id):
    col_angajati.delete_one({"_id": id})
    return redirect(url_for('panou_admin'))

@app.route('/review/<id_client>')
def scrie_review(id_client):
    return render_template('review.html', id_client=id_client)

@app.route('/salveaza_review/<id_client>', methods=['POST'])
def salveaza_review(id_client):
    text_review = request.form.get('mesaj_review')
    db.Client.update_one(
        {"_id": int(id_client)}, 
        {"$set": {"review": text_review}}
    )

    return redirect(url_for('profil_client', id_client=id_client))

@app.route('/admin/descarca_pdf')
def descarca_pdf():
    if not session.get('is_admin'): return redirect(url_for('login'))
    
    angajati_lista = list(col_angajati.find())
    
    pipeline = [
        { '$unwind': '$Achizitie' },
        { '$lookup': {
            'from': 'Servicii',
            'let': { 'id_c': '$_id' },
            'pipeline': [{ '$match': { '$expr': { '$eq': [{ '$toDouble': '$cod_client' }, { '$toDouble': '$$id_c' }] }}}],
            'as': 's_gasit'
        }},
        { '$project': {
            'ID_Client': '$_id',
            'Nume_C': { '$concat': ['$nume', ' ', '$prenume'] },
            'Marca': { '$arrayElemAt': ['$Vehicul.marca', 0] },
            'Model': { '$arrayElemAt': ['$Vehicul.model', 0] },
            'Nr_Inmatriculare': { '$arrayElemAt': ['$Vehicul.nr_inmatriculare', 0] },
            'ID_Achizitie': '$Achizitie.id',
            'Suma': '$Achizitie.suma',
            'Metoda_Plata': '$Achizitie.metoda_plata',
            'Utilizari': '$Achizitie.utilizari_ramase',
            'Data_P': '$Achizitie.data_achizitiei',
            'Cod_Angajat': { '$arrayElemAt': ['$s_gasit.cod_angajat', 0] },
            'Timp_Executie': { '$arrayElemAt': ['$s_gasit.timp', 0] },
            'Produse_Folosite': { '$arrayElemAt': ['$s_gasit.Produs.nume_produs', 0] }
        }}
    ]
    date_achizitii = list(col_clienti.aggregate(pipeline))

    rendered = render_template('pdf_report.html', 
                               all_achizitii=date_achizitii, 
                               all_angajati=angajati_lista)
    
    pdf = pdfkit.from_string(rendered, False, configuration=config)
    
    response = make_response(pdf)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = 'attachment; filename=raport_spalatorie.pdf'
    
    return response

@app.route('/gestioneaza_produse', methods=['POST'])
def gestioneaza_produse():
    actiune = request.form.get('actiune')
    nume = request.form.get('nume_produs')

    if actiune == 'adauga':
        pret = request.form.get('pret_nou')
        if nume and pret:
            col_servicii.insert_one({
                "cod_prod_servici": 0, 
                "cod_client": 0,
                "Produs": [{
                    "id_produs": 1,
                    "nume_produs": nume,
                    "pret_produs": float(pret)
                }]
            })
    
    elif actiune == 'sterge':
        col_servicii.delete_many({"Produs.nume_produs": nume})

    return redirect(url_for('panou_admin'))

if __name__ == '__main__':
    app.run(debug=True)