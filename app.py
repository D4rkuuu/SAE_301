from flask import Flask, render_template

app = Flask(__name__)
application = app

@app.route('/')
def home():
    return render_template('index.html')
@app.route('/mentions-legales')
def mentions_legales():
    return render_template('mentions_legales.html')

@app.errorhandler(404)
def page_non_trouvee(e):
    return render_template(
        'erreur.html',
        code=404,
        titre='Page introuvable',
        message="La page demandée n'existe pas ou a été déplacée."
    ), 404


@app.errorhandler(500)
def erreur_serveur(e):
    return render_template(
        'erreur.html',
        code=500,
        titre='Erreur interne du serveur',
        message="Une erreur inattendue est survenue lors du traitement de votre demande. Réessayez dans quelques instants."
    ), 500

if __name__ == '__main__':
    app.run(debug=True)