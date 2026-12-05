class SearchError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.parameters = []
        self.pages = []
        self.result_count = 0
