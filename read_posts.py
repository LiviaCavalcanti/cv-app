from pypdf import PdfReader
import csv

things2replace = ["Le poste ","Descriptif du poste ","Profil recherché ", "Voir moins"]
def identify_end(text):
    if "L'entreprise\n" in text:
        return False
    return True

def filter_text(main_content):
    i = 0
    elem = main_content[i]
    while "Voir moins" not in elem and i < len(main_content) -1 :
        i +=1
        elem = main_content[i]
    
    description = ' '.join(main_content[:i]) + main_content[i]
    for string in things2replace:
        description = description.replace(string,'')
    profil_recherche = ' '.join(main_content[i+1:])
    return description, profil_recherche

def write2csv(output_filename, company, post_name,description, profil_recherche, filename):
    
    with open(output_filename, 'w', newline='') as csvfile:
        spamwriter = csv.writer(csvfile, delimiter=';',
                                quotechar='"', quoting=csv.QUOTE_MINIMAL)
        spamwriter.writerow([company, post_name,description, profil_recherche, filename])

def read_pdf(file_name):

    reader = PdfReader(file_name)

    content = ""
    for page in reader.pages:
        text = page.extract_text()
        
        if not identify_end(text):
            # print(text.split("L'entreprise")[0])
            break
        # print(text)
        content += text
    return content

def get_fields(file_name):
    content = read_pdf(file_name)
    company = content.split("\n")[1]
    post_name = content.split("\n")[2]
    extra_info = content.split("\n")[3]
    main_content = content.split("\n")[5:]

    description, profil_recherche = filter_text(main_content)

    write2csv(company=company, post_name=post_name,description=description, profil_recherche=profil_recherche, filename=file_name, output_filename='posts/summ.csv')
    return company, post_name, extra_info, f"{description} {profil_recherche}"

# main("posts/Machine Learning Engineer - super.AI - CDI - Télétravail total.pdf")
