from flask import Flask, render_template

app = Flask(__name__)
application = app

@app.route('/')
def home():
    return render_template('index.html')
@app.route('/mentions-legales')
def mentions_legales():
    return render_template('mentions_legales.html')

if __name__ == '__main__':
    app.run(debug=True)