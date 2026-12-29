"use strict";
window.NexusFiles = {
  async extract(file, request) {
    if (!/\.(txt|md|csv|tsv|pdf|docx)$/i.test(file.name) || file.name.length > 200)
      throw new Error("Use arquivos PDF, DOCX, TXT, MD, CSV ou TSV com nome de até 200 caracteres.");
    if (!file.size || file.size > 5_000_000) throw new Error("O arquivo deve ter até 5 MB.");
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",", 2)[1]);
      reader.onerror = () => reject(new Error("Não foi possível ler o arquivo."));
      reader.readAsDataURL(file);
    });
    return (await request("/api/parse-file", {name: file.name, data})).text;
  },
};
